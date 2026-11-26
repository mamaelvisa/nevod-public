# -*- coding: utf-8 -*-
"""T-173 шаг 2: сторож символьного holdout - на синтетических пулах.

ЧТО ЗДЕСЬ СТЕРЕЖЁТСЯ. Прибор отвечает на вопрос «переносится ли семейный
рецепт на символ, которого не было в пуле». Ошибиться он может ТИХО, и
каждый из четырёх способов уже случался в этом проекте:

  * выбросить не тех чемпионов (или не выбросить ничего) - тогда holdout
    тождествен семейной медиане, таблица выглядит нормально, а вердикт
    отвечает на другой вопрос;
  * посчитать медиану не так, как её считает сам пул - тогда control не
    воспроизводит family_config.json и сравнение идёт против рецепта,
    которого нет на живом счету;
  * переиспользовать чужую ногу: ключ без отпечатка конфига - это адрес, а
    адрес не говорит, ЧЕМ считали (T-177: 30.08 медиана сдвинулась 23 -> 24,
    и из 136 ног пересчиталось ноль);
  * молча принять символ, которого в пуле нет, и вернуть медиану всего пула
    под именем holdout.

Тесты синтетические: настоящие каталоги гитигнорны и в worktree их нет.
"""
import os
import sys

import pytest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "scripts"))
sys.path.insert(0, ROOT)

pytestmark = pytest.mark.guard

import t173_symbol_holdout as HO      # noqa: E402
from leg_key import leg_key           # noqa: E402

W1 = ("2025-01-01", "2025-04-01")
W2 = ("2025-04-01", "2025-07-01")


def _pool():
    """40 чемпионов AAAAAA со ступенькой 20 и 40 BBBBBB со ступенькой 40."""
    return ([("AAAAAA", {"grid_step_base_pips_buy": 20, "lots_base_buy": 0.01})] * 40
            + [("BBBBBB", {"grid_step_base_pips_buy": 40, "lots_base_buy": 0.02})] * 40)


def test_holdout_drops_exactly_the_targets_champions():
    """ГЛАВНОЕ УТВЕРЖДЕНИЕ: уходят ровно свои, и медиана это ЧУВСТВУЕТ."""
    pool = _pool()
    ho, dropped, kept = HO.holdout_median(pool, "AAAAAA")
    assert (dropped, kept) == (40, 40)
    assert ho["grid_step_base_pips_buy"] == 40, ho
    ho2, dropped2, kept2 = HO.holdout_median(pool, "BBBBBB")
    assert (dropped2, kept2) == (40, 40)
    assert ho2["grid_step_base_pips_buy"] == 20, ho2
    # символ, которого в пуле нет, не должен выбрасывать НИЧЕГО
    ho3, dropped3, kept3 = HO.holdout_median(pool, "CCCCCC")
    assert (dropped3, kept3) == (0, 80)
    assert ho3 == HO.median_of([c for _s, c in pool])


def test_starved_pool_is_refused_not_medianed():
    """Остаток, который уже не пул, обязан быть отказом, а не рецептом."""
    thin = [("AAAAAA", {"x": 1})] * 40 + [("BBBBBB", {"x": 9})] * 5
    with pytest.raises(SystemExit):
        HO.holdout_median(thin, "AAAAAA")


def test_family_median_equals_a_hand_computed_median():
    """Медиана считается по полям, типы сохраняются, руками сходится."""
    cfgs = [{"g": 10, "t": 1.0}, {"g": 20, "t": 2.0}, {"g": 60, "t": 9.0}]
    med = HO.median_of(cfgs)
    assert med["g"] == 20 and isinstance(med["g"], int)
    assert med["t"] == 2.0 and isinstance(med["t"], float)
    # чётное число вкладчиков - полусумма середины, как у statistics.median
    assert HO.median_of([{"g": 10}, {"g": 20}])["g"] == 15
    # и на настоящем пуле выше: медиана 40 двадцаток и 40 сороковок - 30
    assert HO.median_of([c for _s, c in _pool()])["grid_step_base_pips_buy"] == 30


def test_unknown_symbol_is_refused():
    with pytest.raises(SystemExit):
        HO._require_known("ZZZZZZ", {"EURCAD", "AUDNZD"})
    HO._require_known("EURCAD", {"EURCAD", "AUDNZD"})      # не должен падать


def _built():
    return {"symbol": "AAAAAA", "windows": [W1, W2],
            "configs": {"control": {"g": 24}, "holdout": {"g": 25},
                        "champion": {"g": 30}}}


def test_every_arm_and_window_gets_its_own_key():
    jobs = HO.jobs_for(_built())
    assert len(jobs) == 6
    arms = {v[0] for v in jobs.values()}
    assert arms == set(HO.ARMS)
    # отпечаток в ключе - у трёх рук три разных
    assert len({k.split("__")[1] for k in jobs}) == 3
    # одна и та же рука на двух окнах - два ключа
    ctrl = [k for k, v in jobs.items() if v[0] == "control"]
    assert len(ctrl) == 2 and len(set(ctrl)) == 2


def test_reuse_matches_by_config_hash_and_window():
    """Переиспользование доказывается отпечатком И адресом, иначе пересчёт."""
    jobs = HO.jobs_for(_built())
    key = leg_key("FAMXFER", {"g": 24}, *W1)
    assert key in jobs

    good = {"key": key, "kind": "family", "window": list(W1),
            "equity_max_drawdown": -100.0, "cycles": []}
    cls = HO.classify_reuse(jobs, set(), [good])
    assert key in cls["reused"], cls["why"][key]
    assert len(cls["reused"]) == 1 and len(cls["fresh"]) == 5

    # тот же отпечаток, ДРУГОЕ окно - не улика для этой ноги
    cls = HO.classify_reuse(jobs, set(), [dict(good, window=list(W2))])
    assert key in cls["fresh"], cls["why"][key]

    # другой отпечаток на том же адресе - пересчёт из-за смены рецепта
    other = dict(good, key=leg_key("FAMXFER", {"g": 23}, *W1))
    cls = HO.classify_reuse(jobs, set(), [other])
    assert key in cls["stale"] and "рецепт" in cls["why"][key]

    # ключ БЕЗ отпечатка (так лежат все ноги T033_FAMILY_POOL) - пересчёт
    legacy = dict(good, key="FAM__AAAAAA__%s__%s" % W1)
    cls = HO.classify_reuse(jobs, set(), [legacy])
    assert key in cls["stale"] and "отпечатка" in cls["why"][key]

    # отпечаток совпал, но в строке нет пола и циклов - вердикт не построить
    thin = {"key": key, "kind": "family", "window": list(W1)}
    cls = HO.classify_reuse(jobs, set(), [thin])
    assert key in cls["stale"] and "пол" in cls["why"][key]

    # своя карточка того же ключа - переиспользуется молча и законно
    cls = HO.classify_reuse(jobs, {key}, [])
    assert key in cls["reused"]


def test_pool_leg_of_another_arm_is_not_this_arms_evidence():
    """Семейная нога пула не годится в чемпионскую руку и наоборот: адрес -
    это символ, окно И рука, а не одно окно."""
    jobs = HO.jobs_for(_built())
    champ_key = leg_key("CHAMP", {"g": 30}, *W1)
    row = {"key": leg_key("FAMXFER", {"g": 30}, *W1), "kind": "family",
           "window": list(W1), "equity_max_drawdown": -100.0, "cycles": []}
    cls = HO.classify_reuse(jobs, set(), [row])
    assert champ_key in cls["fresh"], cls["why"][champ_key]


def _cyc(profit, closed=True):
    return [{"closed": closed, "close_time": "2025-02-01 00:00",
             "open_time": "2025-01-05 00:00", "profit": profit}]


def test_verdict_is_paired_window_by_window():
    """Счёт ведётся по окнам, а не по сумме, и выигрыш засчитан только в
    обеих крайностях среза."""
    cards = {
        ("control", W1[0], W1[1]): ({"net_profit_liquidation": 100.0,
                                     "equity_max_drawdown": -100.0,
                                     "trades": 50}, _cyc(100.0)),
        ("holdout", W1[0], W1[1]): ({"net_profit_liquidation": 200.0,
                                     "equity_max_drawdown": -100.0,
                                     "trades": 60}, _cyc(200.0)),
        ("control", W2[0], W2[1]): ({"net_profit_liquidation": 100.0,
                                     "equity_max_drawdown": -100.0,
                                     "trades": 50}, _cyc(100.0)),
        ("holdout", W2[0], W2[1]): ({"net_profit_liquidation": 10.0,
                                     "equity_max_drawdown": -100.0,
                                     "trades": 40}, _cyc(10.0)),
    }
    pc = HO.paired_counts(cards, [W1, W2], "holdout", "control")
    assert (pc["n"], pc["won"], pc["lost"], pc["split"]) == (2, 1, 1, 0), pc
    # сумма разниц положительна (+110) - и это НЕ вердикт: парно 1 из 2
    assert sum(pc["deltas"]) > 0

    # окно, где посчитана только одна рука, из суда выпадает целиком
    del cards[("control", W2[0], W2[1])]
    pc = HO.paired_counts(cards, [W1, W2], "holdout", "control")
    assert pc["n"] == 1, pc


def test_summary_table_carries_a_trades_column():
    """Стоящее правило CLAUDE.md: таблица результатов несёт число сделок."""
    cards = {("control", W1[0], W1[1]): ({"net_profit_liquidation": 100.0,
                                          "equity_max_drawdown": -100.0,
                                          "trades": 137}, _cyc(100.0))}
    text = "\n".join(HO.summary_table(cards, [W1]))
    assert "сделок" in text and "137" in text
