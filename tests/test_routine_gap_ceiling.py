# -*- coding: utf-8 -*-
"""Фильтр «рутинных дневных перерывов» не смеет глотать месячные дыры.

Найдено 09.08.2026. У EURCHF ТРИ отдельных двухмесячных провала (июль-авг
2023, янв-февр 2024, июль-авг 2025) - каждый ровно 1488.18 ч, каждый
начинается в одну и ту же минуту суток (23:54, последний тик торгового
дня). Все три дали одинаковый ключ шаблона, счётчик достиг порога 3, и
фильтр классифицировал их как «ежедневный перерыв брокера» - detect_gaps
не видел САМЫХ БОЛЬШИХ дыр файла, исправно рапортуя рождественские 38 ч
рядом. Поймал их только реестр плотности - избыточная проверка.

Урок: повторяемость не есть рутинность. Систематическая потеря архива
тоже повторяется, а месячные пропуски по построению одинаковой длины.
Настоящий дневной перерыв длится минуты - потолок длительности обязателен.
"""
import python_bridge.tick_cache as tc


def _gap(start: str, hours: float) -> dict:
    return {"start": start, "end": start, "duration_hours": hours}


def test_three_identical_two_month_holes_survive():
    """Ровно сигнатура EURCHF: три гэпа по 1488.18 ч с одного времени суток."""
    gaps = [_gap("2023-06-30T23:54:59", 1488.18),
            _gap("2023-12-29T23:54:50", 1488.18),
            _gap("2025-06-30T23:54:58", 1488.17)]
    assert tc._drop_routine_daily_gaps(gaps) == gaps


def test_genuine_daily_breaks_are_still_dropped():
    """Настоящий ежедневный перерыв (минуты, каждый день) режется как раньше."""
    gaps = [_gap(f"2024-01-{d:02d}T23:54:00", 0.17) for d in (2, 3, 4, 5)]
    assert tc._drop_routine_daily_gaps(gaps) == []


def test_mixture_keeps_the_holes_and_drops_the_breaks():
    breaks = [_gap(f"2024-01-{d:02d}T23:54:00", 0.17) for d in (2, 3, 4)]
    holes = [_gap("2023-06-30T23:54:59", 1488.18),
             _gap("2023-12-29T23:54:50", 1488.18),
             _gap("2025-06-30T23:54:58", 1488.17)]
    out = tc._drop_routine_daily_gaps(breaks + holes)
    assert out == holes


def test_long_gaps_do_not_feed_the_pattern_counter():
    """Два коротких + один длинный с тем же ключом: длинный не должен ни
    считаться в шаблон, ни резаться им."""
    gaps = [_gap("2024-01-02T23:54:00", 0.17),
            _gap("2024-01-03T23:54:00", 0.17),
            _gap("2023-06-30T23:54:59", 1488.18)]
    out = tc._drop_routine_daily_gaps(gaps)
    assert len(out) == 3            # порог 3 не достигнут короткими


def test_ceiling_is_generous_but_finite():
    assert 2.0 <= tc._DAILY_PATTERN_MAX_HOURS <= 12.0


# --- второй слой той же болезни: ярлык праздника без потолка (09.08.2026) ---

def test_a_two_month_hole_is_never_tagged_holiday():
    """После фикса рутинного фильтра дыры EURCHF стали видимы - и тут же
    получили ярлыки «Independence Day»/«Thanksgiving»: правило «праздник
    внутри пролёта» не имело потолка, а в два месяца праздник попадает
    всегда. Repair праздничные гэпы пропускает - и отчитался «+0 тиков,
    исцелён». Потолок = _MAX_HOLIDAY_HOURS, тот же, каким авто-разбор
    судит допустимое закрытие: два правила не могут расходиться в том,
    что такое правдоподобный праздник."""
    g = [{"start": "2023-06-30T23:54:59", "end": "2023-09-01T00:05:55",
          "duration_hours": 1488.18}]
    out = tc._tag_known_holiday_gaps(g)
    assert out[0].get("holiday") is None


def test_a_real_christmas_closure_is_still_tagged():
    g = [{"start": "2023-12-22T23:55:08", "end": "2023-12-26T10:00:00",
          "duration_hours": 82.1}]
    out = tc._tag_known_holiday_gaps(g)
    assert out[0].get("holiday")


def test_the_ceilings_agree():
    """Потолок ярлыка и потолок авто-разбора - ОДНА константа."""
    assert tc._MAX_HOLIDAY_HOURS == 120.0
