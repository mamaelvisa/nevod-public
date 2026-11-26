# -*- coding: utf-8 -*-
"""Опыт T-293: ДО и ПОСЛЕ правки допуска, с вердиктом по записанному предсказанию.

ЗАЧЕМ. Цену слота в этом проекте назначали четырежды и каждый раз объявляли победу без
парного замера: менялась и правка, и нагрузка, и длина окна разом, так что приписать
изменение было нечему. Этот прибор снимает ОДНИ И ТЕ ЖЕ величины до и после, на ОДНОЙ И
ТОЙ ЖЕ кампании, и сам сверяет их с предсказанием, записанным заранее.

ЧТО СНИМАЕТСЯ (всё - замер, ни одного объявленного числа):
  * темп карточек в час за последние N минут - это и есть польза, ради которой всё;
  * воркеров живьём и цена слота по приватной памяти группы;
  * придушивания: дельта memory.events high за окно наблюдения. Ноль обязателен - иначе
    рост числа воркеров куплен реклеймом, а это не победа, а 14.09 заново;
  * доступная память: если она ушла в пол, темп вырастет ненадолго.

ПРЕДСКАЗАНИЕ (T-297, записано до ночи): 33-36 воркеров вместо 24 и 280-330 карточек в
час вместо 186-194. Если темп НЕ вырос - потолок здесь диск, а не память, и это тоже
ответ, закрывающий задачу.

    python -X utf8 scripts/t293_experiment.py --after --window 30
    python -X utf8 scripts/t293_experiment.py --compare
    python -X utf8 scripts/t293_experiment.py --self-test
"""
import argparse
import glob
import io
import json
import os
import sys
import time

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
BASE = os.path.join(ROOT, "docs", "reports", "T293_baseline.json")
AFTER = os.path.join(ROOT, "docs", "reports", "T293_after.json")
OUT = os.path.join(ROOT, "docs", "reports", "T293_experiment.txt")
#: предсказание, записанное ДО опыта (T-297)
PREDICT = {"workers": (33, 36), "rate": (280, 330)}


def card_rate(minutes, patterns=("run_catalog/T260_CENT_*_M24/d*.json*",
                                 "run_catalog/T260_ALFA_*_M24/d*.json*")):
    """Карточек в час за последние N минут. Считаются ОБА профиля: кампания одна."""
    now = time.time()
    n = 0
    for pat in patterns:
        for p in glob.glob(os.path.join(ROOT, pat)):
            try:
                if (now - os.path.getmtime(p)) / 60.0 <= minutes:
                    n += 1
            except OSError:
                continue
    return n * 60.0 / float(max(1, minutes))


def snapshot(window_min=30, probe=None):
    """Один снимок опыта: темп, воркеры, цена слота, придушивания, память."""
    import farm_memprofile as fm
    ask = probe or fm.ask
    a = ask()
    time.sleep(2.0)
    b = ask()
    prof = fm.profile([a, b])
    sl_a = (a.get("slice") or {}).get("high_events", 0)
    sl_b = (b.get("slice") or {}).get("high_events", 0)
    mem = b.get("mem") or {}
    return {"ts": time.strftime("%Y-%m-%d %H:%M"),
            "rate": round(card_rate(window_min), 1), "window_min": window_min,
            "workers": prof["workers"], "plateau_mb": round(prof["plateau_mb"], 1),
            "throttle_delta": int(sl_b) - int(sl_a),
            "avail_mb": round(mem.get("avail_mb", 0.0), 1),
            "slice_mb": round((b.get("slice") or {}).get("current_mb", 0.0), 1)}


def judge(before, after, predict=PREDICT):
    """Вердикт по КАЖДОЙ половине предсказания отдельно, с числом."""
    out = []
    w, r = after.get("workers", 0), after.get("rate", 0.0)
    lo, hi = predict["workers"]
    out.append(("воркеров", "%d -> %d" % (before.get("workers", 0), w),
                "предсказано %d-%d" % (lo, hi), lo <= w <= hi))
    lo, hi = predict["rate"]
    out.append(("карточек в час", "%.0f -> %.0f" % (before.get("rate", 0.0), r),
                "предсказано %d-%d" % (lo, hi), lo <= r <= hi))
    thr = after.get("throttle_delta", 0)
    out.append(("придушиваний", "%d за окно" % thr, "обязан быть ноль", thr == 0))
    grew = r > before.get("rate", 0.0) * 1.05
    out.append(("темп вырос", "да" if grew else "НЕТ", "иначе потолок - диск", grew))
    return out


def render(before, after, rows):
    L = ["ОПЫТ T-293: допуск по живой памяти против доли от общей",
         "ДО:    %s - воркеров %d, %.0f карточек в час, цена слота %.0f МБ"
         % (before.get("ts", "?"), before.get("workers", 0), before.get("rate", 0.0),
            before.get("plateau_mb", 0.0)),
         "ПОСЛЕ: %s - воркеров %d, %.0f карточек в час, цена слота %.0f МБ"
         % (after.get("ts", "?"), after.get("workers", 0), after.get("rate", 0.0),
            after.get("plateau_mb", 0.0)),
         ""]
    hdr = "%-18s %-18s %-24s %s" % ("что", "стало", "предсказание", "сошлось")
    L += [hdr, "-" * len(hdr)]
    for name, got, want, ok in rows:
        L.append("%-18s %-18s %-24s %s" % (name, got, want, "да" if ok else "НЕТ"))
    L += ["-" * len(hdr), ""]
    hit = sum(1 for _, _, _, ok in rows if ok)
    L.append("СОШЛОСЬ %d ИЗ %d." % (hit, len(rows)))
    if not [r for r in rows if r[0] == "темп вырос" and r[3]]:
        L.append("ТЕМП НЕ ВЫРОС - значит потолок здесь ДИСК, а не память. Это ответ, а не")
        L.append("неудача: он закрывает задачу и запрещает дальше двигать память.")
    elif hit == len(rows):
        L.append("Правка сделала то, что обещала, и не купила это придушиваниями.")
    else:
        L.append("Часть предсказания промахнулась - разбирать надо промах, а не радоваться")
        L.append("попаданию: именно промах несёт новое знание.")
    L.append("")
    L.append("ПАМЯТЬ ПОСЛЕ: доступно %.0f ГБ, слайс воркеров %.0f ГБ"
             % (after.get("avail_mb", 0.0) / 1024.0, after.get("slice_mb", 0.0) / 1024.0))
    return NL.join(L) + NL


def self_test():
    # ВЕРДИКТ ПО КАЖДОЙ ПОЛОВИНЕ ОТДЕЛЬНО, и придушивания судятся всегда
    before = {"ts": "до", "workers": 24, "rate": 190.0, "plateau_mb": 4649.0}
    good = {"ts": "после", "workers": 35, "rate": 300.0, "throttle_delta": 0,
            "plateau_mb": 4460.0, "avail_mb": 40000.0, "slice_mb": 150000.0}
    rows = judge(before, good)
    assert all(ok for _, _, _, ok in rows), rows
    assert "СОШЛОСЬ 4 ИЗ 4" in render(before, good, rows)
    # ТЕМП НЕ ВЫРОС - прибор обязан назвать это ОТВЕТОМ, а не неудачей
    flat = dict(good, rate=190.0, workers=35)
    txt = render(before, flat, judge(before, flat))
    assert "потолок здесь ДИСК" in txt, txt
    # ПРИДУШИВАНИЯ ЛОМАЮТ ПОБЕДУ, даже когда темп вырос
    thr = dict(good, throttle_delta=5000)
    rows2 = judge(before, thr)
    assert not [r for r in rows2 if r[0] == "придушиваний"][0][3]
    assert "СОШЛОСЬ 3 ИЗ 4" in render(before, thr, rows2)
    # ВОРКЕРОВ БОЛЬШЕ ПРЕДСКАЗАННОГО - это тоже промах, а не успех
    many = dict(good, workers=48)
    assert not [r for r in judge(before, many) if r[0] == "воркеров"][0][3]
    # ТЕМП СЧИТАЕТСЯ ПО ОКНУ: пустой каталог даёт ноль, а не деление на ноль
    assert card_rate(30, patterns=("нет_такого/*.json",)) == 0.0
    print("самопроверка t293_experiment: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--after", action="store_true", help="снять снимок ПОСЛЕ правки")
    ap.add_argument("--baseline", action="store_true", help="перезаписать снимок ДО")
    ap.add_argument("--compare", action="store_true", help="свести и вынести вердикт")
    ap.add_argument("--window", type=int, default=30, help="окно для темпа, минут")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if a.baseline or a.after:
        snap = snapshot(a.window)
        path = BASE if a.baseline else AFTER
        io.open(path, "w", encoding="utf-8", newline="\n").write(
            json.dumps(snap, ensure_ascii=False, indent=1))
        print(json.dumps(snap, ensure_ascii=False, indent=1))
        print("записан", os.path.relpath(path, ROOT))
        if not a.compare:
            return 0
    if a.compare:
        if not (os.path.exists(BASE) and os.path.exists(AFTER)):
            print("нужны оба снимка: %s и %s" % (BASE, AFTER))
            return 1
        before = json.load(io.open(BASE, encoding="utf-8"))
        after = json.load(io.open(AFTER, encoding="utf-8"))
        # база записана в другом формате (rate_30min) - приводим к общему
        if "rate" not in before:
            before["rate"] = before.get("rate_30min", 0.0)
        txt = render(before, after, judge(before, after))
        io.open(OUT, "w", encoding="utf-8", newline="\n").write(txt)
        print(txt, end="")
        print("отчёт:", os.path.relpath(OUT, ROOT))
        return 0
    ap.print_help()
    return 0


if __name__ == "__main__":
    sys.exit(main())
