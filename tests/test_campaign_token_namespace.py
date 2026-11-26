# -*- coding: utf-8 -*-
"""Токен кампании обязан различать ПРОГОНЫ, а не только фолды.

Найдено 09.08.2026 при четырёх параллельных walk-forward. Фолдовые
каталоги у всех прогонов называются одинаково, и токен из одного базового
имени давал «fold5_IS» и золоту, и CADCHF. Следствия: раннер пятого фолда
CADCHF подхватил бы 12 конфигов убитой золотой кампании из общего
watch-каталога, а зачистка кампании (pkill по токену) снесла бы живой
раннер ЧУЖОЙ пары на том же номере фолда - механика инцидента -10004 на
уровне watch-каталогов. Тот же класс уже чинился для исследований
(per-study namespace, 91f6c1f); walk_forward тогда не тронули.
"""
import python_bridge.optimize_supervisor_config_fast as of


def test_same_fold_of_different_runs_gets_different_tokens():
    a = of._campaign_token("run_catalog/T13R_XAUUSD/fold5_IS")
    b = of._campaign_token("run_catalog/T36_CADCHF/fold5_IS")
    assert a != b
    assert a == "T13R_XAUUSD_fold5_IS" and b == "T36_CADCHF_fold5_IS"


def test_resume_of_the_same_campaign_keeps_its_token():
    """Резюм = тот же путь = тот же токен: на этом держится вся изоляция."""
    p = "run_catalog/T36_AUDNZD/fold3_IS"
    assert of._campaign_token(p) == of._campaign_token(p)


def test_top_level_campaigns_keep_their_old_tokens():
    """Самостоятельные кампании (родитель run_catalog) сохраняют прежние
    токены - иначе их резюм и маркеры _ACTIVE_CAMPAIGN_* осиротели бы."""
    assert of._campaign_token("run_catalog/EURUSD_KOPILKA_V4") == "EURUSD_KOPILKA_V4"


def test_tokens_do_not_shadow_each_other_in_pkill_patterns():
    """Зачистка ищет 'campaign_watch_<token>[/_ ]'. Старый токен не должен
    быть подстрокой нового пути и наоборот - иначе pkill одной кампании
    зацепит другую."""
    old = "fold0_IS"
    new = of._campaign_token("run_catalog/T36_AUDNZD/fold0_IS")
    assert f"campaign_watch_{old}" not in f"campaign_watch_{new}/"
    assert f"campaign_watch_{new}" not in f"campaign_watch_{old}/"
