"""Statistics helpers: time-weighted averages, tallies and confidence intervals."""
from __future__ import annotations

import math
from typing import List, Sequence, Tuple

# Two-sided 95% Student-t critical values, indexed by degrees of freedom.
_T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365,
        8: 2.306, 9: 2.262, 10: 2.228, 12: 2.179, 15: 2.131, 20: 2.086, 30: 2.042}


class TimeAverage:
    """Time-weighted mean of a piecewise-constant signal inside [start, stop)."""

    def __init__(self, start: float, stop: float) -> None:
        """Create an accumulator that only counts time inside the window."""
        self.start = start
        self.stop = stop
        self._last_t = 0.0
        self._value = 0.0
        self._area = 0.0

    def update(self, t: float, value: float) -> None:
        """Record that the signal changes to ``value`` at time ``t``."""
        self._integrate(t)
        self._value = value

    def _integrate(self, t: float) -> None:
        """Add the area of the current value from the last change up to ``t``."""
        lo = max(self._last_t, self.start)
        hi = min(t, self.stop)
        if hi > lo:
            self._area += self._value * (hi - lo)
        self._last_t = max(self._last_t, t)

    def mean(self, now: float) -> float:
        """Return the time average over the window, integrating up to ``now``."""
        self._integrate(now)
        span = min(now, self.stop) - self.start
        return self._area / span if span > 0 else 0.0


class Tally:
    """Collect observations and report count, mean and percentiles."""

    def __init__(self) -> None:
        """Create an empty tally."""
        self.values: List[float] = []

    def add(self, x: float) -> None:
        """Add one observation."""
        self.values.append(x)

    @property
    def count(self) -> int:
        """Return the number of observations."""
        return len(self.values)

    def mean(self) -> float:
        """Return the sample mean (NaN when empty)."""
        return sum(self.values) / len(self.values) if self.values else math.nan

    def percentile(self, q: float) -> float:
        """Return the q-th percentile (0-100) with linear interpolation."""
        return percentile(self.values, q)


def percentile(values: Sequence[float], q: float) -> float:
    """Return the q-th percentile (0-100) of ``values``; NaN when empty."""
    if not values:
        return math.nan
    xs = sorted(values)
    pos = (len(xs) - 1) * q / 100.0
    lo = math.floor(pos)
    hi = min(lo + 1, len(xs) - 1)
    return xs[lo] + (xs[hi] - xs[lo]) * (pos - lo)


def t_critical(df: int) -> float:
    """Return the two-sided 95% Student-t critical value for ``df`` degrees of freedom."""
    if df <= 0:
        return math.nan
    if df > 30:
        return 1.96
    key = max(k for k in _T95 if k <= df)
    return _T95[key]


def mean_ci(values: Sequence[float]) -> Tuple[float, float]:
    """Return (mean, 95% half-width) across independent replications."""
    xs = [v for v in values if not math.isnan(v)]
    n = len(xs)
    if n == 0:
        return math.nan, math.nan
    m = sum(xs) / n
    if n == 1:
        return m, math.nan
    var = sum((x - m) ** 2 for x in xs) / (n - 1)
    return m, t_critical(n - 1) * math.sqrt(var / n)
