"""Statistics helpers: time-weighted averages, tallies and confidence intervals."""
from __future__ import annotations

import math
from typing import Sequence, Tuple

from bkitevsim.models.statistics import Tally, TimeAverage, percentile

# Two-sided 95% Student-t critical values, indexed by degrees of freedom.
_T95 = {1: 12.706, 2: 4.303, 3: 3.182, 4: 2.776, 5: 2.571, 6: 2.447, 7: 2.365,
        8: 2.306, 9: 2.262, 10: 2.228, 12: 2.179, 15: 2.131, 20: 2.086, 30: 2.042}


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
