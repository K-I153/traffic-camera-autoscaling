import os, sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "app", "scaler"))
from forecast import HoltForecaster, SeasonalNaiveForecaster, ScaleDownStabilizer, replicas_needed


def test_holt_follows_a_rising_rate():
    f = HoltForecaster()
    for r in [1, 2, 3, 4, 5, 6]:
        f.update(r)
    assert f.forecast(3) > 6  # trend extrapolated


def test_holt_never_negative():
    f = HoltForecaster()
    for r in [10, 5, 1, 0, 0]:
        f.update(r)
    assert f.forecast(20) >= 0


def test_seasonal_predicts_the_next_wave():
    # period of 10 steps: quiet (1/s) for 7 steps then wave (10/s) for 3 steps
    pattern = [1] * 7 + [10] * 3
    s = SeasonalNaiveForecaster(10)
    for r in pattern * 2:
        s.update(r)
    s.update(1)  # first step of the third period
    # 7 steps later the wave starts again: forecast must be 10
    assert s.forecast(7) == 10
    assert s.forecast(3) == 1


def test_replicas_needed_and_clamp():
    assert replicas_needed(0, 0, 0.5, 0.7, 20, 2, 8) == 2          # idle -> min
    assert replicas_needed(10, 0, 0.5, 0.7, 20, 2, 8) == 8          # 10*0.5/0.7=7.14 -> 8
    assert replicas_needed(100, 0, 0.5, 0.7, 20, 2, 8) == 8         # clamp to max
    assert replicas_needed(0, 200, 0.5, 0.7, 20, 2, 8) == 8         # backlog only: 10/s -> 8


def test_scale_down_is_delayed():
    s = ScaleDownStabilizer(3)
    assert s.apply(6) == 6
    assert s.apply(2) == 6
    assert s.apply(2) == 6
    assert s.apply(2) == 2  # the 6 left the window
