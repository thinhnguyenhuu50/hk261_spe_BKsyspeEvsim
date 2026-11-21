"""Reusable statistics helpers for discrete-event models."""
from __future__ import annotations

import math
from typing import List, Sequence


class TimeAverage:
    """Time-weighted mean of a piecewise-constant signal inside [start, stop)."""

    def __init__(self, start: float, stop: float) -> None:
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
        self.values: List[float] = []

    def add(self, x: float) -> None:
        self.values.append(x)

    @property
    def count(self) -> int:
        return len(self.values)

    def mean(self) -> float:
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


__all__ = ["Tally", "TimeAverage", "percentile"]
