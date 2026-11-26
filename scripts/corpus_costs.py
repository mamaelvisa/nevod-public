# -*- coding: utf-8 -*-
"""Сторож ОДНОРОДНОСТИ ИЗДЕРЖЕК: корпус, где смешаны две цены входа, считать нельзя.

ЗАЧЕМ (T-296, 14.09.2026). Класс ошибки ударил ДВАЖДЫ и оба раза молча.
* 11.09: марафон брал конфиг чемпиона как есть и считал с НУЛЕВЫМ спредом на любом
  профиле - центовая карточка вышла бит в бит равной robo. Починили тем, что пад едет
  конфигом (spread_pad_pips), но 670 уже посчитанных карточек остались лежать.
* 14.09: эти 670 попали в сравнение профилей, и прибор выдал "порядок ног держится,
  корреляция 0.92" - вывод, построенный на сравнении пада 0.3 против НУЛЯ, то есть
  издержки оказались не внутрь, а наружу. Поймано случайной проверкой одной карточки,
  а не прибором; без неё оно ушло бы в отчёт.

ПОЧЕМУ СТОРОЖ ЖИВЁТ ЗДЕСЬ, А НЕ В ЛИНТЕ. Линт смотрит на КОД (как читают каталог), а
эта беда в ДАННЫХ: файлы валидны, читаются, метрики на месте, и только цена входа у них
разная. Поэтому отказывать обязан тот, кто корпус СЧИТАЕТ: анализатор, увидевший в одном
каталоге два разных пада или карточки без пада вовсе, должен остановиться и назвать
числом, чего и сколько, а не усреднить два режима издержек.

    python -X utf8 scripts/corpus_costs.py --audit                 # все каталоги марафона
    python -X utf8 scripts/corpus_costs.py --audit --prefix T260_CENT
    python -X utf8 scripts/corpus_costs.py --self-test
"""
import argparse
import glob
import io
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
sys.path.insert(0, os.path.join(ROOT, "scripts"))

NL = chr(10)
PAD_FIELD = "spread_pad_pips"


class MixedCosts(RuntimeError):
    """Корпус несёт больше одной цены входа - считать по нему нельзя."""


def card_pad(card):
    """Пад карточки или None, если его нет вовсе (карточка старого режима).

    ЧИТАЕТСЯ ИЗ ВСЕХ ЧЕТЫРЁХ МЕСТ, где карточка его носит (T-503, 30.09): payload,
    верхний уровень, config и payload.config. Раньше читались только первые два, и
    карточка книги издержек с config.spread_pad_pips = 0.0 (БЕЗ СПРЕДА) считалась
    "без пометки" - смешанный каталог проходил допуск как однородный."""
    if not isinstance(card, dict):
        return None
    pl = card.get("payload") or {}
    for v in (pl.get(PAD_FIELD), card.get(PAD_FIELD),
              (card.get("config") or {}).get(PAD_FIELD), (pl.get("config") or {}).get(PAD_FIELD)):
        if v is not None:
            return float(v)
    return None


def census(cat_dir, reader=None, sample=0):
    """{пад: сколько карточек} по каталогу. Ключ None - карточки без пада.

    ВЫБОРКА ПО КРАЯМ, А НЕ СЛУЧАЙНАЯ (sample > 0): смесь режимов всегда лежит на
    границе старого и нового, потому что каталог растёт по датам стартов, а режим
    меняется во времени. Края - это самое дешёвое место, где две цены встречаются;
    середину можно не читать, пока края согласны. Полная перепись - sample=0."""
    from python_bridge.catalog import cardfile
    read = reader or cardfile.read_json
    files = sorted(glob.glob(os.path.join(cat_dir, "d*.json"))
                   + glob.glob(os.path.join(cat_dir, "d*.json.gz")))
    if sample and len(files) > 2 * sample:
        files = files[:sample] + files[-sample:]
    out = {}
    for p in files:
        try:
            v = card_pad(read(p))
        except (OSError, ValueError):
            continue
        out[v] = out.get(v, 0) + 1
    return out


def verdict(cens):
    """(однороден ли, что сказать). Три исхода, и различать их обязательно.

    ОТСУТСТВИЕ ПОЛЯ - НЕ ДОКАЗАТЕЛЬСТВО ДРУГОГО РЕЖИМА (14.09, моя же ошибка в этом
    самом приборе). Поле spread_pad_pips начали писать в карточку между 12.09 21:34 и
    13.09 08:56; всё, что посчитано раньше, поля не несёт - но пад применялся, он ехал
    конфигом с 11.09. Проверено сверкой: CADCHF d20220601 старая и пересчитанная с падом
    1.2 совпали точно (доход 1929.03, сделок 760, просадка 911.05). Прочитав пустое поле
    как нулевой спред, я отправил в карантин 670 годных карточек и заставил ферму считать
    их заново. Это ровно "ОТСУТСТВИЕ, ПРОЧИТАННОЕ КАК ДОКАЗАТЕЛЬСТВО" из хроники.

    Поэтому: ДВА РАЗНЫХ ЧИСЛА - смесь и отказ; число рядом с непомеченными - режим НЕ
    ДОКУМЕНТИРОВАН, предупреждение и сверка одного окна; всё непомеченное - тоже лишь
    "не документирован"."""
    if not cens:
        return False, "карточек нет"
    nums = sorted(k for k in cens if k is not None)
    blank = cens.get(None, 0)
    if len(nums) > 1:
        parts = ", ".join("%.2f: %d" % (k, cens[k]) for k in nums)
        if blank:
            parts += ", без пометки: %d" % blank
        return False, "СМЕСЬ РЕЖИМОВ (%s)" % parts
    if len(nums) == 1 and not blank:
        return True, "пад %.2f у всех %d карточек" % (nums[0], cens[nums[0]])
    if len(nums) == 1 and blank:
        return True, ("пад %.2f у %d карточек, ещё %d без пометки (поле моложе их - "
                      "сверить одно окно пересчётом)" % (nums[0], cens[nums[0]], blank))
    return True, ("все %d карточек без пометки: режим НЕ ДОКУМЕНТИРОВАН, но это не значит "
                  "нулевой спред - проверяется только пересчётом" % blank)


def require_uniform(cat_dirs, reader=None, sample=0):
    """Отказать, если хоть один каталог неоднороден. Возвращает {каталог: пад}.

    ЭТО ДОПУСК АНАЛИЗАТОРА К РАБОТЕ: усреднять два режима издержек нельзя, и молчаливое
    усреднение уже дало ложный вывод 14.09."""
    pads, bad = {}, []
    for d in cat_dirs:
        c = census(d, reader, sample)
        ok, why = verdict(c)
        if not ok:
            bad.append("%s: %s" % (os.path.basename(d), why))
        else:
            nums = [k for k in c if k is not None]
            pads[d] = nums[0] if nums else None      # None - режим не документирован
    if bad:
        raise MixedCosts("корпус неоднороден по издержкам, считать нельзя:" + NL
                         + NL.join("  " + b for b in bad))
    return pads


def render(rows):
    L = ["ОДНОРОДНОСТЬ ИЗДЕРЖЕК ПО КАТАЛОГАМ (T-296)",
         "Смесь двух цен входа в одном каталоге - это не корпус, а два корпуса подряд.",
         ""]
    hdr = "%-34s %-9s %s" % ("каталог", "вердикт", "что внутри")
    L += [hdr, "-" * len(hdr)]
    bad = 0
    for name, ok, why in rows:
        if not ok:
            bad += 1
        L.append("%-34s %-9s %s" % (name, "ОК" if ok else "КРАСНЫЙ", why))
    L += ["-" * len(hdr), ""]
    L.append("КАТАЛОГОВ: %d, из них красных: %d" % (len(rows), bad))
    if bad:
        L.append("ЧТО ДЕЛАТЬ: карточки старого режима убрать из каталога (в карантин, не")
        L.append("удалять - это улика) и дать кампании пересчитать освободившиеся окна.")
    return NL.join(L) + NL


def self_test():
    # ОДНОРОДНЫЙ КОРПУС ПРОХОДИТ
    ok, why = verdict({0.3: 111})
    assert ok and "0.30" in why, why
    # СМЕСЬ ПАДОВ - ОТКАЗ, и в тексте оба числа
    ok, why = verdict({0.3: 10, 1.5: 5})
    assert not ok and "0.30" in why and "1.50" in why, why
    # МОЯ ОШИБКА 14.09, ПРИКОЛОЧЕННАЯ СЮДА: 670 карточек без пометки рядом с 481
    # помеченными - это НЕ смесь режимов. Поле моложе тех карточек, пад в них был;
    # сверка пересчётом совпала точно. Прочитав пустое поле как нулевой спред, я
    # отправил годные карточки в карантин и заставил ферму считать их заново.
    ok, why = verdict({None: 670, 1.5: 481})
    assert ok, why
    assert "670" in why and "сверить" in why, why
    # ВЕСЬ КАТАЛОГ БЕЗ ПОМЕТКИ - режим неизвестен, и это НЕ повод объявлять его нулевым
    ok, why = verdict({None: 56})
    assert ok and "НЕ ДОКУМЕНТИРОВАН" in why and "не значит" in why, why
    # А ВОТ ДВА РАЗНЫХ ЧИСЛА - настоящая смесь, и тут отказ обязателен
    ok, why = verdict({0.3: 10, 1.5: 5, None: 7})
    assert not ok and "СМЕСЬ" in why and "без пометки: 7" in why, why
    # ПУСТОЙ КАТАЛОГ НЕ ОДНОРОДЕН: нечего считать - это не повод считать
    assert verdict({})[0] is False
    # ПАД ЧИТАЕТСЯ ИЗ payload И С ВЕРХНЕГО УРОВНЯ
    assert card_pad({"payload": {"spread_pad_pips": 1.9}}) == 1.9
    assert card_pad({"spread_pad_pips": 0.3}) == 0.3
    assert card_pad({"payload": {}}) is None
    # ДОПУСК ОТКАЗЫВАЕТ ИСКЛЮЧЕНИЕМ, а не возвратом - чтобы нельзя было не заметить
    import tempfile, json
    d1, d2 = tempfile.mkdtemp(), tempfile.mkdtemp()
    for i, pad in enumerate((0.3, 0.3)):
        io.open(os.path.join(d1, "d2022060%d.json" % i), "w", encoding="utf-8").write(
            json.dumps({"payload": {"spread_pad_pips": pad}}))
    for i, pad in enumerate((1.5, None)):
        io.open(os.path.join(d2, "d2022060%d.json" % i), "w", encoding="utf-8").write(
            json.dumps({"payload": {} if pad is None else {"spread_pad_pips": pad}}))
    reader = lambda p: json.load(io.open(p, encoding="utf-8"))
    assert require_uniform([d1], reader) == {d1: 0.3}
    # d2 несёт 1.5 и одну без пометки - это ДОПУСКАЕТСЯ (поле моложе карточки)
    assert require_uniform([d1, d2], reader)[d2] == 1.5
    # а вот два разных числа в одном каталоге - отказ
    d3 = tempfile.mkdtemp()
    for i, pad in enumerate((0.3, 1.5)):
        io.open(os.path.join(d3, "d2022060%d.json" % i), "w", encoding="utf-8").write(
            json.dumps({"payload": {"spread_pad_pips": pad}}))
    try:
        require_uniform([d3], reader)
        raise AssertionError("смесь обязана отказать")
    except MixedCosts as e:
        assert "СМЕСЬ" in str(e), str(e)
    txt = render([("A", True, "пад 0.30 у всех 10 карточек"), ("B", False, "СМЕСЬ")])
    assert "КРАСНЫЙ" in txt and "карантин" in txt, txt
    print("самопроверка corpus_costs: OK")
    return 0


def main():
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--audit", action="store_true", help="пройти по каталогам марафона")
    ap.add_argument("--prefix", default="T260_", help="какие каталоги смотреть")
    ap.add_argument("--sample", type=int, default=25,
                    help="сколько карточек с каждого края читать (0 - все)")
    ap.add_argument("--out", default="")
    ap.add_argument("--self-test", action="store_true")
    a = ap.parse_args()
    if a.self_test:
        return self_test()
    if not a.audit:
        ap.print_help()
        return 0
    dirs = sorted(d for d in glob.glob(os.path.join(ROOT, "run_catalog", a.prefix + "*"))
                  if os.path.isdir(d))
    rows = []
    for d in dirs:
        ok, why = verdict(census(d, sample=a.sample))
        rows.append((os.path.basename(d), ok, why))
    txt = render(rows)
    if a.out:
        io.open(a.out, "w", encoding="utf-8", newline="\n").write(txt)
    print(txt, end="")
    return 1 if any(not ok for _, ok, _ in rows) else 0


if __name__ == "__main__":
    sys.exit(main())
