"""Forecasting and sizing logic of the predictive autoscaler (pure functions, unit-tested)."""
import math
from collections import deque


class HoltForecaster:
    """Holt's linear exponential smoothing: tracks a level and a trend of the arrival rate."""

    def __init__(self, alpha=0.5, beta=0.3):
        self.alpha, self.beta = alpha, beta
        self.level = None
        self.trend = 0.0

    def update(self, rate: float):
        if self.level is None:
            self.level = rate
            return
        prev = self.level
        self.level = self.alpha * rate + (1 - self.alpha) * (self.level + self.trend)
        self.trend = self.beta * (self.level - prev) + (1 - self.beta) * self.trend

    def forecast(self, steps_ahead: float) -> float:
        if self.level is None:
            return 0.0
        return max(0.0, self.level + steps_ahead * self.trend)


class SeasonalNaiveForecaster:
    """Waves repeat: the rate expected in `h` steps is the rate observed one period before that moment."""

    def __init__(self, period_steps: int):
        self.period = period_steps
        self.hist = deque(maxlen=period_steps * 4)

    def update(self, rate: float):
        self.hist.append(rate)

    def ready(self) -> bool:
        return len(self.hist) >= self.period

    def forecast(self, steps_ahead: int) -> float:
        if not self.ready():
            return 0.0
        idx = len(self.hist) - 1 + int(steps_ahead) - self.period
        idx = min(max(idx, 0), len(self.hist) - 1)
        return self.hist[idx]


def replicas_needed(rate_per_s: float, backlog: int, service_time_s: float,
                    target_util: float, drain_window_s: float, min_r: int, max_r: int) -> int:
    """Workers needed to serve the forecast rate AND drain the current backlog in drain_window_s."""
    total_rate = rate_per_s + backlog / max(drain_window_s, 1.0)
    need = math.ceil(total_rate * service_time_s / target_util) if total_rate > 0 else 0
    return max(min_r, min(max_r, need))


class ScaleDownStabilizer:
    """Scale up at once, scale down only to the highest value wanted during the last `window` steps."""

    def __init__(self, window_steps: int):
        self.recent = deque(maxlen=max(window_steps, 1))

    def apply(self, desired: int) -> int:
        self.recent.append(desired)
        return max(self.recent)
