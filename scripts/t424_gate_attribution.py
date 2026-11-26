# -*- coding: utf-8 -*-
"""T-424: КАКОЙ ПАСПОРТНЫЙ ПРИЗНАК НА САМОМ ДЕЛЕ ОТКАЗЫВАЕТ.

ВОПРОС ЗАДАЧИ. Паспортные ворота отбирают конфиг по признакам, посчитанным
на ТОМ ЖЕ окне, на котором его потом судят. Про чемпионов проект это знает
и ранжировать без проверки переноса запретил; про сами ворота никто не
спрашивал, а они узкие: пул кампании проходит 1 из 100 у GBPCHF и 2 из 100
у NZDUSD.

ДВА ОТВЕТА ЗДЕСЬ, И ОНИ РАЗНОГО РОДА.

ПЕРВЫЙ - АРИФМЕТИЧЕСКИЙ, ПРОГОНОВ НЕ ТРЕБУЕТ. Из восьми признаков четыре
от судейского окна не зависят вовсе (конфиг и флаги прогона), а четыре
зависят. И среди зависимых два НЕ МОГУТ переноситься по построению:
  * window_days при профиле lab-4y требует 1000 дней, а половина
    четырёхлетнего окна - около 750. На половине отказывают ВСЕ кандидаты
    сразу, поэтому спрашивать эти ворота у половины бессмысленно; ради
    этого и заведён профиль fold.
  * has_monster спрашивает, лежит ли в окне САМАЯ БОЛЬШАЯ 60-дневная
    экскурсия ЛЕНТЫ. Это свойство ОКНА, а не кандидата: все кандидаты,
    судимые на одном окне, получают один и тот же ответ. Различающей силы
    между кандидатами у него НОЛЬ, а при делении окна пополам ровно одна
    половина содержит монстра и вторая отказывает всем.
Оставшиеся два - both_legs и no_dead_side - на укороченном окне становятся
ЛЕГЧЕ: лет для покрытия меньше, а корзины обрезаны срезом. Смещение
названо, и оно одностороннее.

ВТОРОЙ - ПЕРЕПИСЬ ПО СЕРТИФИКАТАМ. Судья пишет сертификат рядом с
карточкой, и в нём стоит вердикт ПО КАЖДОМУ признаку. Значит можно не
рассуждать, а посчитать, кто отказывает.

ГРАНИЦА КОРПУСА, НАЗВАННАЯ ВСЛУХ. Сертификаты на диске сняты с корпуса
T215/V9/T330/T294 - это УЖЕ отобранные чемпионские карточки. Узкие ворота
из задачи (1 из 100) относятся к ПУЛАМ КАМПАНИЙ, а их сертификаты здесь не
лежат. Поэтому доли отказа отсюда на пулы НЕ переносятся, и это сказано в
отчёте, а не подразумевается.

ЗАПУСК:
    python -X utf8 scripts/t424_gate_attribution.py --self-test
    python -X utf8 scripts/t424_gate_attribution.py
"""
# netprofit:ok - денег не судит вовсе, считает вердикты судьи.
# table:ok - таблица ОПИСАТЕЛЬНАЯ: перепись отказов, не вердикт рычага.
# rank:ok - ранжирования нет; признаки не выбираются по деньгам.
import argparse
import collections
import glob
import json
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

CERT_DIR = os.path.join(ROOT, "run_catalog", "CHAMPION_CERTS")
OUT_TXT = os.path.join(ROOT, "docs", "reports", "T424_gate_attribution.txt")
OUT_JSON = os.path.join(ROOT, "docs", "reports", "T424_gate_attribution.json")

#: Признак -> (зависит ли от СУДЕЙСКОГО окна, чем именно).
#: Классификация обязана покрывать ВСЕ признаки, которые встретятся в
#: сертификатах: новый признак, проскочивший без разбора, - это ровно та
#: тишина, ради которой задача и заведена (самопроверка 5).
WINDOW_BOUND = {
    "window_days": (True, "длина самого окна; на половине четырёхлетнего "
                          "окна порог 1000 дней отказывает ВСЕМ"),
    "has_monster": (True, "свойство ОКНА, а не кандидата: все кандидаты на "
                          "одном окне получают один ответ, различающей "
                          "силы ноль"),
    "both_legs": (True, "считается по годам окна; на коротком окне ЛЕГЧЕ"),
    "no_dead_side": (True, "возраст корзин; срез обрезает их, на коротком "
                           "окне ЛЕГЧЕ"),
    "finite_deposit": (False, "флаги прогона: депозит и стоп-аут"),
    "validator_clean": (False, "только конфиг"),
    "axes_live": (False, "только конфиг: лоты сторон и кап"),
    "costs_on": (False, "флаги прогона: своп и комиссия"),
}


def campaign_of(path):
    """Кампания, из которой карточка: первый кусок имени до двойного
    подчёркивания. Популяции НЕ смешиваются - в этом половина вопроса."""
    base = os.path.basename(path)
    head = base.split("__")[0]
    return head.split("_")[0] or "?"


def attribute(certs):
    """Кто отказывает. Возвращает переписи: сколько раз признак встречен,
    сколько раз провалил и сколько раз он ОДИН решил отказ.

    "Решил один" важнее общего числа: признак, который валит только за
    компанию с другими, ничего не фильтрует сам по себе.
    """
    out = {"n": 0, "passed": 0, "seen": collections.Counter(),
           "failed": collections.Counter(), "alone": collections.Counter(),
           "by_campaign": collections.Counter(),
           "passed_by_campaign": collections.Counter()}
    for c in certs or []:
        out["n"] += 1
        camp = c.get("campaign") or "?"
        out["by_campaign"][camp] += 1
        if c.get("passed"):
            out["passed"] += 1
            out["passed_by_campaign"][camp] += 1
        for k in (c.get("criteria") or {}):
            out["seen"][k] += 1
        hf = c.get("hard_fail") or []
        for k in hf:
            out["failed"][k] += 1
        if len(hf) == 1:
            out["alone"][hf[0]] += 1
    return out


def unclassified(seen):
    """Признаки, встреченные в сертификатах, но не разобранные выше."""
    return sorted(k for k in seen if k not in WINDOW_BOUND)


def load(cert_dir=CERT_DIR):
    out = []
    for p in sorted(glob.glob(os.path.join(cert_dir, "*.cert.json"))):
        try:
            with open(p, encoding="utf-8") as f:
                d = json.load(f)
        except Exception:                                    # noqa: BLE001
            continue
        d["campaign"] = campaign_of(p)
        out.append(d)
    return out


def _selftest() -> int:
    certs = [
        {"passed": True, "campaign": "T215", "hard_fail": [],
         "criteria": {"window_days": {}, "no_dead_side": {}}},
        {"passed": False, "campaign": "T215", "hard_fail": ["no_dead_side"],
         "criteria": {"window_days": {}, "no_dead_side": {}}},
        {"passed": False, "campaign": "V9",
         "hard_fail": ["no_dead_side", "both_legs"],
         "criteria": {"no_dead_side": {}, "both_legs": {}}},
    ]
    a = attribute(certs)

    # 1. СЧИТАЮТСЯ ВСЕ, А ПРОШЕДШИЕ - ОТДЕЛЬНО.
    assert a["n"] == 3 and a["passed"] == 1, a

    # 2. "РЕШИЛ ОДИН" НЕ ТО ЖЕ, ЧТО "ПРОВАЛИЛ". no_dead_side валит дважды,
    #    но решает отказ в одиночку только раз - признак, валящий лишь за
    #    компанию, сам по себе не фильтрует.
    assert a["failed"]["no_dead_side"] == 2, a["failed"]
    assert a["alone"]["no_dead_side"] == 1, a["alone"]
    assert a["alone"]["both_legs"] == 0, a["alone"]

    # 3. ПОПУЛЯЦИИ НЕ СМЕШИВАЮТСЯ: узкие ворота из задачи относятся к
    #    пулам кампаний, и складывать их с чемпионскими нельзя.
    assert a["by_campaign"]["T215"] == 2 and a["by_campaign"]["V9"] == 1, a
    assert a["passed_by_campaign"]["V9"] == 0, a

    # 4. КАМПАНИЯ ЧИТАЕТСЯ ИЗ ИМЕНИ ФАЙЛА, а не угадывается.
    assert campaign_of("run_catalog/X/T215_CENT_AUDCAD__p90__real.cert.json") \
        == "T215"
    assert campaign_of("V9__abc__x.cert.json") == "V9"

    # 5. НОВЫЙ ПРИЗНАК НЕ ПРОСКОЧИТ МОЛЧА. Ровно эта тишина и есть предмет
    #    задачи: ворота, про которые никто не спросил.
    assert unclassified({"window_days": 1}) == []
    assert unclassified({"window_days": 1, "новый_признак": 1}) \
        == ["новый_признак"]

    # 6. КЛАССИФИКАЦИЯ ПОКРЫВАЕТ ВОСЕМЬ ПРИЗНАКОВ СУДЬИ, и ровно четыре из
    #    них зависят от судейского окна.
    assert len(WINDOW_BOUND) == 8, len(WINDOW_BOUND)
    assert sum(1 for v in WINDOW_BOUND.values() if v[0]) == 4

    print("t424_gate_attribution: 6 самопроверок пройдено")
    return 0


def render(a):
    import provenance
    L = ["T-424: КАКОЙ ПАСПОРТНЫЙ ПРИЗНАК НА САМОМ ДЕЛЕ ОТКАЗЫВАЕТ"]
    L.append(provenance.stamp(
        profile="сертификаты судьи lab-4y, прогонов НЕ делалось",
        units={"сертификатов": a["n"], "признаков": len(WINDOW_BOUND)},
        window="окна карточек, каждое своё",
        source="run_catalog/CHAMPION_CERTS/*.cert.json"))
    L.append("")
    L.append("ЗАВИСИМОСТЬ ПРИЗНАКА ОТ СУДЕЙСКОГО ОКНА")
    L.append("%-17s %-10s %s" % ("признак", "от окна", "чем именно"))
    for k in sorted(WINDOW_BOUND):
        dep, why = WINDOW_BOUND[k]
        L.append("%-17s %-10s %s" % (k, "ДА" if dep else "нет", why))
    L.append("")
    L.append("КТО ОТКАЗЫВАЕТ (сертификатов %d, прошло %d, отказано %d)"
             % (a["n"], a["passed"], a["n"] - a["passed"]))
    L.append("%-17s %9s %9s %11s" % ("признак", "встречен", "провалил",
                                     "решил один"))
    for k in sorted(a["seen"], key=lambda x: (-a["failed"][x], x)):
        L.append("%-17s %9d %9d %11d"
                 % (k, a["seen"][k], a["failed"][k], a["alone"][k]))
    dead = [k for k in a["seen"] if a["failed"][k] == 0]
    L.append("")
    L.append("НИ РАЗУ НЕ ОТКАЗАЛИ: %s" % (", ".join(sorted(dead)) or "нет"))
    L.append("  Это не похвала воротам, а отсутствие различающей силы на")
    L.append("  ЭТОЙ популяции: такой признак ничего не фильтрует и его")
    L.append("  узость ничего не стоит.")
    multi = (a["n"] - a["passed"]) - sum(a["alone"].values())
    L.append("")
    L.append("ОТКАЗОВ ПО НЕСКОЛЬКИМ ПРИЗНАКАМ СРАЗУ: %d из %d"
             % (multi, a["n"] - a["passed"]))
    L.append("  Значит убрать один признак почти ничего не откроет: карточка")
    L.append("  валится сразу по нескольким, и ворота узки не одним местом.")
    L.append("")
    L.append("ПО КАМПАНИЯМ - ПОПУЛЯЦИИ РАЗНЫЕ И НЕ СКЛАДЫВАЮТСЯ")
    L.append("%-10s %9s %9s" % ("кампания", "карточек", "прошло"))
    for camp in sorted(a["by_campaign"], key=lambda x: -a["by_campaign"][x]):
        L.append("%-10s %9d %9d" % (camp, a["by_campaign"][camp],
                                    a["passed_by_campaign"][camp]))
    L.append("")
    L.append("ГРАНИЦА КОРПУСА: здесь лежат сертификаты УЖЕ отобранных")
    L.append("чемпионских карточек. Узкие ворота из задачи - 1 из 100 у")
    L.append("GBPCHF, 2 из 100 у NZDUSD - относятся к ПУЛАМ КАМПАНИЙ, чьи")
    L.append("сертификаты на диск не писались. Доли отказа отсюда на пулы НЕ")
    L.append("переносятся; чтобы их получить, судью надо прогнать по пулу.")
    return "\n".join(L) + "\n"


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--self-test", action="store_true")
    a_ = ap.parse_args()
    if a_.self_test:
        return _selftest()
    certs = load()
    if not certs:
        print("сертификатов нет: %s" % CERT_DIR)
        return 1
    a = attribute(certs)
    bad = unclassified(a["seen"])
    if bad:
        print("[ворота] НЕРАЗОБРАННЫЕ ПРИЗНАКИ: %s - дописать в WINDOW_BOUND"
              % ", ".join(bad), flush=True)
    text = render(a)
    with open(OUT_TXT, "w", encoding="utf-8") as f:
        f.write(text)
    with open(OUT_JSON, "w", encoding="utf-8") as f:
        json.dump({"seen": dict(a["seen"]), "failed": dict(a["failed"]),
                   "alone": dict(a["alone"]), "n": a["n"],
                   "passed": a["passed"],
                   "by_campaign": dict(a["by_campaign"]),
                   "passed_by_campaign": dict(a["passed_by_campaign"]),
                   "window_bound": {k: v[0] for k, v in WINDOW_BOUND.items()}},
                  f, ensure_ascii=False, indent=1)
    print(text)
    return 0 if not bad else 1


if __name__ == "__main__":
    raise SystemExit(main())
