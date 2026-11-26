from python_bridge.engine.gap import is_gap
from python_bridge.engine.settings import EngineSettings


def test_is_gap_absolute_pips_mode():
    s = EngineSettings(gap_min_pips=10, gap_min_percent=0)
    points_per_pip = 10  # 5-digit quote
    step_points = 100
    assert not is_gap(s, distance_points=100, step_points=step_points, points_per_pip=points_per_pip)
    assert not is_gap(s, distance_points=109, step_points=step_points, points_per_pip=points_per_pip)
    assert is_gap(s, distance_points=200, step_points=step_points, points_per_pip=points_per_pip)


def test_is_gap_percent_mode_when_pips_disabled():
    s = EngineSettings(gap_min_pips=0, gap_min_percent=50)
    step_points = 100
    # threshold = (100/100) * 50 = 50 points beyond step
    assert not is_gap(s, distance_points=140, step_points=step_points, points_per_pip=10)
    assert is_gap(s, distance_points=151, step_points=step_points, points_per_pip=10)
