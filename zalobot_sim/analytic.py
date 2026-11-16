"""Closed-form results of the six queueing models, used to verify the simulator.

Every function returns a dict with the same keys:
``rho`` (per-server utilisation), ``L``, ``Lq``, ``W``, ``Wq``, ``p_block``
and ``lam_eff`` (accepted arrival rate). ``lam`` and ``mu`` are rates (1/s).
"""
from __future__ import annotations

import math
from typing import Dict


def erlang_b(n: int, a: float) -> float:
    """Return the Erlang-B blocking probability for ``n`` servers and load ``a`` Erlang."""
    b = 1.0
    for k in range(1, n + 1):
        b = a * b / (k + a * b)
    return b


def erlang_c(c: int, a: float) -> float:
    """Return the Erlang-C probability that an arrival must wait (needs a < c)."""
    if a >= c:
        return 1.0
    b = erlang_b(c, a)
    rho = a / c
    return b / (1.0 - rho * (1.0 - b))


def mm1(lam: float, mu: float) -> Dict[str, float]:
    """Return M/M/1 measures (infinite queue, stable only for lam < mu)."""
    rho = lam / mu
    if rho >= 1:
        return _unstable(rho, lam)
    return {"rho": rho, "L": rho / (1 - rho), "Lq": rho * rho / (1 - rho),
            "W": 1 / (mu - lam), "Wq": rho / (mu - lam), "p_block": 0.0, "lam_eff": lam}


def mmc(lam: float, mu: float, c: int) -> Dict[str, float]:
    """Return M/M/c measures (Erlang-C waiting, infinite queue)."""
    a = lam / mu
    rho = a / c
    if rho >= 1:
        return _unstable(rho, lam)
    pw = erlang_c(c, a)
    wq = pw / (c * mu - lam)
    w = wq + 1 / mu
    return {"rho": rho, "L": lam * w, "Lq": lam * wq, "W": w, "Wq": wq,
            "p_block": 0.0, "lam_eff": lam}


def mminf(lam: float, mu: float) -> Dict[str, float]:
    """Return M/M/inf measures (pure delay: N ~ Poisson(lam/mu))."""
    a = lam / mu
    return {"rho": a, "L": a, "Lq": 0.0, "W": 1 / mu, "Wq": 0.0, "p_block": 0.0, "lam_eff": lam}


def mmck(lam: float, mu: float, c: int, k: int) -> Dict[str, float]:
    """Return M/M/c/K measures by solving the birth-death chain (K = places in system)."""
    if k < c:
        raise ValueError("K must be >= c")
    a = lam / mu
    weights = []
    w = 1.0
    for n in range(k + 1):
        if n > 0:
            w *= a / min(n, c)
        weights.append(w)
    total = sum(weights)
    p = [x / total for x in weights]
    p_block = p[k]
    lam_eff = lam * (1 - p_block)
    big_l = sum(n * pn for n, pn in enumerate(p))
    lq = sum((n - c) * pn for n, pn in enumerate(p) if n > c)
    busy = big_l - lq
    return {"rho": busy / c, "L": big_l, "Lq": lq, "W": big_l / lam_eff,
            "Wq": lq / lam_eff, "p_block": p_block, "lam_eff": lam_eff}


def mm1k(lam: float, mu: float, k: int) -> Dict[str, float]:
    """Return M/M/1/K measures."""
    return mmck(lam, mu, 1, k)


def mmnn(lam: float, mu: float, n: int) -> Dict[str, float]:
    """Return M/M/n/n (Erlang loss) measures; p_block equals Erlang-B."""
    return mmck(lam, mu, n, n)


def predict(servers: float, capacity: float, lam: float, mu: float) -> Dict[str, float]:
    """Dispatch to the right formula from the station shape (c, K)."""
    if math.isinf(servers):
        return mminf(lam, mu)
    c = int(servers)
    if math.isinf(capacity):
        return mm1(lam, mu) if c == 1 else mmc(lam, mu, c)
    return mmck(lam, mu, c, int(capacity))


def _unstable(rho: float, lam: float) -> Dict[str, float]:
    """Return the result for an unstable infinite queue (measures diverge)."""
    inf = math.inf
    return {"rho": rho, "L": inf, "Lq": inf, "W": inf, "Wq": inf, "p_block": 0.0, "lam_eff": lam}
