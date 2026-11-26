"""Analytic (Jackson network) values used to validate the simulator.

With Poisson arrivals, exponential service, FCFS and state-independent
routing, the network of design Figure 1.1 is an open Jackson network: each
node behaves like an independent M/M/c queue fed with the rate given by the
traffic equations (design section 1.2.1). By the arrival theorem, a question
that visits the LLM k times spends k * E[r_LLM] there on average, whatever
its path, so the mean response time of a service is the sum of the mean
node response times along its path.
"""
from __future__ import annotations

import math
from typing import Any, Dict

from .config import DEADLINE_S2, DEADLINE_S3, NODES, ShopBotConfig


def erlang_c(servers: int, offered: float) -> float:
    """Return the Erlang C probability that an arrival must wait (M/M/c).

    Uses the stable Erlang B recursion. Returns 1.0 when the queue is unstable.
    """
    if offered >= servers:
        return 1.0
    blocking = 1.0
    for k in range(1, servers + 1):
        blocking = offered * blocking / (k + offered * blocking)
    rho = offered / servers
    return blocking / (1.0 - rho * (1.0 - blocking))


def node_metrics(lam: float, mean_service: float, servers: float) -> Dict[str, float]:
    """Return U, E[n], E[nq], E[r], E[w] of an M/M/c queue (c may be ``math.inf``).

    For M/M/inf, ``U`` is the mean number of busy servers, as in
    ``QueueStationLP.summary``.
    """
    offered = lam * mean_service
    if math.isinf(servers):
        return {"lam": lam, "U": offered, "E_n": offered, "E_nq": 0.0,
                "E_r": mean_service, "E_w": 0.0, "stable": True}
    c = int(servers)
    if offered >= c:
        return {"lam": lam, "U": math.inf, "E_n": math.inf, "E_nq": math.inf,
                "E_r": math.inf, "E_w": math.inf, "stable": False}
    wait = erlang_c(c, offered) * mean_service / (c - offered)
    return {"lam": lam, "U": offered / c, "E_n": lam * (wait + mean_service),
            "E_nq": lam * wait, "E_r": wait + mean_service, "E_w": wait, "stable": True}


def traffic(cfg: ShopBotConfig) -> Dict[str, float]:
    """Solve the traffic equations of design section 1.2.1 (arrival rate per node)."""
    lam = cfg.lam
    loop = (1.0 - cfg.f) * cfg.p           # LLM -> Read Database after each call
    lam_llm = cfg.q * lam / (1.0 - loop)
    return {"classifier": lam, "llm": lam_llm, "read": loop * lam_llm,
            "reply": cfg.q * lam, "write": lam}


def analyze(cfg: ShopBotConfig) -> Dict[str, Any]:
    """Return the analytic metrics of the design for configuration ``cfg``.

    Keys: ``nodes`` (per-node metrics), ``E_R_S1``, ``E_R_S2``, ``E_R_S3``,
    ``E_T_err``, the question mix ``P_S2``/``P_S3``/``P_err``, mean reads and
    LLM calls, ``stable``, ``meets_deadlines`` and ``bottleneck``.
    """
    rates = traffic(cfg)
    nodes = {n: node_metrics(rates[n], cfg.mean_service(n), cfg.servers(n)) for n in NODES}
    stable = all(m["stable"] for m in nodes.values())
    loop = (1.0 - cfg.f) * cfg.p
    reads_s3 = 1.0 / (1.0 - loop)          # mean reads of an answered S3 question
    r = {n: nodes[n]["E_r"] for n in NODES}
    e_r_s2 = r["classifier"] + r["llm"] + r["reply"]
    e_r_s3 = r["classifier"] + (reads_s3 + 1.0) * r["llm"] + reads_s3 * r["read"] + r["reply"]
    answer = (1.0 - cfg.f) * (1.0 - cfg.p)  # an LLM call ends with the answer
    p_s2, p_s3 = answer, answer * loop / (1.0 - loop)
    finite = {n: m["U"] for n, m in nodes.items() if not math.isinf(cfg.servers(n))}
    error_rate = cfg.f * rates["llm"]
    return {
        "lam": cfg.lam,
        "nodes": nodes,
        "stable": stable,
        "E_R_S1": r["classifier"] + r["write"],
        "E_R_S2": e_r_s2,
        "E_R_S3": e_r_s3,
        "E_R_ask": (p_s2 * e_r_s2 + p_s3 * e_r_s3) / (p_s2 + p_s3) if p_s2 + p_s3 else math.nan,
        "E_T_err": 1.0 / error_rate if error_rate > 0 else math.inf,
        "P_S2": p_s2,
        "P_S3": p_s3,
        "P_err": cfg.f / (1.0 - loop),
        "reads_S3": reads_s3,
        "llm_calls_per_question": 1.0 / (1.0 - loop),
        "meets_deadlines": stable and e_r_s2 <= DEADLINE_S2 and e_r_s3 <= DEADLINE_S3,
        "bottleneck": max(finite, key=finite.get),
        "min_R_S2": cfg.s_classifier + cfg.s_llm + cfg.s_reply,
        "min_R_S3": (cfg.s_classifier + (reads_s3 + 1.0) * cfg.s_llm
                     + reads_s3 * cfg.s_read + cfg.s_reply),
    }


def stability_limit(cfg: ShopBotConfig) -> Dict[str, float]:
    """Return, per node with finite servers, the arrival rate lambda at which U = 1."""
    unit = traffic(cfg.replace(n_chat=1, lambda_chat=1.0))  # rates per unit lambda
    return {n: cfg.servers(n) / (unit[n] * cfg.mean_service(n))
            for n in NODES if not math.isinf(cfg.servers(n)) and unit[n] > 0}


def lambda_max(cfg: ShopBotConfig, tol: float = 1e-6) -> float:
    """Return the largest lambda meeting both deadlines with every node stable.

    E[R_S2] and E[R_S3] increase with lambda, so bisection applies.
    """
    def ok(lam: float) -> bool:
        return analyze(cfg.replace(n_chat=1, lambda_chat=lam))["meets_deadlines"]

    hi = min(stability_limit(cfg).values())
    lo = 0.0
    if not ok(1e-9):
        return 0.0
    while hi - lo > tol:
        mid = 0.5 * (lo + hi)
        lo, hi = (mid, hi) if ok(mid) else (lo, mid)
    return lo
