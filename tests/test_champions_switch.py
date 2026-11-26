# -*- coding: utf-8 -*-
"""T-215 (05.09, operator: «переключай драйверы на T215_CHAMPIONS»): every
driver asks scripts/champions.py which card is the champion - the passported
list first, the nominal list as fallback - and the answer names its list.
"""
import importlib.util
import json
import os
import sys

import pytest

pytestmark = pytest.mark.guard

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SCRIPTS = os.path.join(ROOT, "scripts")
sys.path.insert(0, SCRIPTS)


def _mod():
    spec = importlib.util.spec_from_file_location("champions_t", os.path.join(SCRIPTS, "champions.py"))
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _tree(tmp_path):
    root = tmp_path
    for sym, rid in (("NZDCAD", "646fcc15"), ("EURGBP", "9ed9cbbf")):
        d = root / "run_catalog" / ("V9_%s_CONS" % sym)
        d.mkdir(parents=True)
        (d / ("%s_NA_NA_NA_BS_%s.json" % (sym, rid))).write_text("{}", encoding="utf-8")
        (d / ("%s_NA_NA_NA_BS_%s.cert.json" % (sym, rid))).write_text("{}", encoding="utf-8")   # must be ignored
    t215 = root / "run_catalog" / "T215_CHAMPIONS"
    t215.mkdir()
    (t215 / "champions.json").write_text(json.dumps([
        {"catalog": "V9_NZDCAD_CONS", "symbol": "NZDCAD", "run_id": "646fcc15", "score": 2.58,
         "top": [{"rank": 1, "run_id": "646fcc15", "source": "run_catalog/V9_NZDCAD_CONS/NZDCAD_NA_NA_NA_BS_646fcc15.json"}]}]),
        encoding="utf-8")
    t187 = root / "run_catalog" / "T187_CHAMPIONS"
    t187.mkdir()
    (t187 / "champions.json").write_text(json.dumps([
        {"catalog": "V9_NZDCAD_CONS", "run_id": "42913d10"},
        {"catalog": "V9_EURGBP_CONS", "run_id": "9ed9cbbf"}]), encoding="utf-8")
    return str(t215 / "champions.json"), str(t187 / "champions.json"), str(root)


def test_passported_list_wins_where_it_has_the_symbol(tmp_path):
    m = _mod()
    t215, t187, root = _tree(tmp_path)
    e = m.effective("NZDCAD", t215=t215, t187=t187, root=root)
    assert e["list"] == "T215" and e["passported"] and e["run_id"] == "646fcc15"
    assert e["source"].endswith("646fcc15.json") and not e["source"].endswith(".cert.json")


def test_nominal_list_is_the_fallback_and_says_so(tmp_path):
    m = _mod()
    t215, t187, root = _tree(tmp_path)
    e = m.effective("EURGBP", t215=t215, t187=t187, root=root)
    assert e["list"] == "T187" and not e["passported"] and e["run_id"] == "9ed9cbbf"
    assert e["source"].endswith("9ed9cbbf.json")


def test_unknown_symbol_stops_loudly(tmp_path):
    """НЕИЗВЕСТНЫЙ символ здесь ВЫДУМАННЫЙ, и это принципиально: 13.09 тест сломался,
    потому что стоял XAUUSD - настоящая пара, которую в тот день внесли в реестр
    отстранённых, и вместо "не знаю такого" стало прилетать "отстранён". Проверка
    неизвестности обязана брать символ, которого не может быть ни в одном реестре."""
    m = _mod()
    t215, t187, root = _tree(tmp_path)
    with pytest.raises(SystemExit):
        m.champion_card("ZZZQQQ", t215=t215, t187=t187, root=root)


def test_all_effective_lists_each_symbol_once(tmp_path):
    m = _mod()
    t215, t187, root = _tree(tmp_path)
    rows = m.all_effective(t215=t215, t187=t187, root=root)
    assert [r["symbol"] for r in rows] == ["EURGBP", "NZDCAD"]
    assert {r["symbol"]: r["list"] for r in rows} == {"EURGBP": "T187", "NZDCAD": "T215"}


@pytest.mark.parametrize("driver", ["side_lot_sweep.py", "news_pause_sweep.py",
                                    "t206_volpause_sweep.py", "t211_skim_sweep.py"])
def test_every_sweep_driver_resolves_through_champions(driver):
    src = open(os.path.join(SCRIPTS, driver), encoding="utf-8").read()
    assert "from champions import champion_card" in src, driver
    assert "T187_CHAMPIONS" not in src.split("def _champion_card")[1].split("def ")[0], driver


def test_describe_names_a_lab_only_passport(tmp_path):
    m = _mod()
    t215, t187, root = _tree(tmp_path)
    rows = json.load(open(t215, encoding="utf-8"))
    rows[0]["realmoney"] = {"passport": False, "hard_fail": ["no_dead_side"], "ratio": 1.19}
    json.dump(rows, open(t215, "w", encoding="utf-8"))
    e = m.effective("NZDCAD", t215=t215, t187=t187, root=root)
    assert m.realmoney_word(e).startswith(" [паспорт ЛАБОРАТОРНЫЙ")
    rows[0]["realmoney"] = {"passport": True, "ratio": 3.37}
    json.dump(rows, open(t215, "w", encoding="utf-8"))
    assert "выжил" in m.realmoney_word(m.effective("NZDCAD", t215=t215, t187=t187, root=root))
    assert m.realmoney_word({"realmoney": None}) == ""


def test_list_source_resolves_to_the_gz_twin(tmp_path):
    """T-231 regression: the T215 list stores the card as X.json; after compression
    only X.json.gz exists and effective() answered source "" - every passported
    champion looked missing to the drivers (found 06.09 night, champion_card AUDCAD)."""
    import gzip
    m = _mod()
    t215, t187, root = _tree(tmp_path)
    rows = json.load(open(t215, encoding="utf-8"))
    src = rows[0]["top"][0]["source"] if rows[0].get("top") else None
    assert src, "fixture must name a source"
    plain = os.path.join(root, src)
    data = open(plain, "rb").read()
    with gzip.open(plain + ".gz", "wb") as f:
        f.write(data)
    os.remove(plain)
    e = m.effective("NZDCAD", t215=t215, t187=t187, root=root)
    assert e["source"].endswith(".json.gz") and os.path.exists(e["source"])
