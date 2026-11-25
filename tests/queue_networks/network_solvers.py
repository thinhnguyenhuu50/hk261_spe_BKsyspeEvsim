"""Pure-Python analytical solvers for queueing network verification.

Supports:
1. Open Jackson Networks (Tandem, Split/Merge DAG, Self-Feedback, Multi-Node Cycles)
   via Traffic Equations + Birth-Death steady-state per station.
2. Small Non-Jackson Finite-Capacity 2-Station Loss Networks (with optional feedback)
   via exact CTMC stationary distribution (pi * Q = 0).
3. Closed Queueing Networks (Gordon-Newell with M/M/1 and M/M/inf stations)
   via exact Mean Value Analysis (MVA, Lecture pe5).
"""
from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any, Dict, List, Sequence, Tuple

from bkitevsim.models.network import _solve_linear_system
from bkitevsim.models.queueing import INF
from tests.queue_models.queue_test_support import _steady_state


@dataclass(frozen=True)
class StationSpec:
    """Analytical parameters of a single station in a queueing network."""

    name: str
    servers: float
    mean_service: float
    capacity: float = INF


def solve_traffic_equations(
    gamma: Sequence[float],
    P: Sequence[Sequence[float]],
) -> Tuple[List[float], List[float]]:
    """Solve (I - P^T) lambda = gamma and return (lambdas, visit_ratios)."""
    m = len(gamma)
    A = [
        [(1.0 if i == j else 0.0) - P[j][i] for j in range(m)]
        for i in range(m)
    ]
    lambdas = _solve_linear_system(A, list(gamma))
    if any(lam < -1e-9 or not math.isfinite(lam) for lam in lambdas):
        raise ValueError(f"Traffic equations have no valid non-negative solution: {lambdas}")
    lambdas = [max(0.0, lam) for lam in lambdas]
    gamma_total = sum(gamma)
    visits = [lam / gamma_total if gamma_total > 0 else 0.0 for lam in lambdas]
    return lambdas, visits


def solve_open_jackson(
    stations: Sequence[StationSpec],
    gamma: Sequence[float],
    P: Sequence[Sequence[float]],
) -> Dict[str, Any]:
    """Compute exact steady-state metrics for an Open Jackson Network."""
    m = len(stations)
    lambdas, visits = solve_traffic_equations(gamma, P)
    gamma_total = sum(gamma)

    station_results: List[Dict[str, float]] = []
    E_N_net = 0.0
    E_R_net = 0.0

    for i, st in enumerate(stations):
        if math.isfinite(st.capacity):
            raise ValueError(
                f"Station '{st.name}' has finite capacity K={st.capacity}; "
                f"Jackson product-form requires infinite buffers (K = inf)."
            )
        lam_i = lambdas[i]
        mu_i = 1.0 / st.mean_service
        if math.isfinite(st.servers) and lam_i >= st.servers * mu_i:
            raise ValueError(
                f"Station '{st.name}' is unstable: lambda={lam_i:.4f} >= c*mu={st.servers * mu_i:.4f}"
            )
        if lam_i <= 0.0:
            ss = {
                "U": 0.0,
                "p_B": 0.0,
                "E_n": 0.0,
                "E_nq": 0.0,
                "E_r": st.mean_service,
                "E_w": 0.0,
                "lam_eff": 0.0,
            }
        else:
            ss = _steady_state(lam_i, st.mean_service, st.servers, INF)
        st_dict = {
            "name": st.name,
            "lam": lam_i,
            "V": visits[i],
            "U": ss["U"],
            "p_B": ss["p_B"],
            "E_n": ss["E_n"],
            "E_nq": ss["E_nq"],
            "E_r": ss["E_r"],
            "E_w": ss["E_w"],
        }
        station_results.append(st_dict)
        E_N_net += ss["E_n"]
        E_R_net += visits[i] * ss["E_r"]

    return {
        "stations": station_results,
        "X_net": gamma_total,
        "E_N_net": E_N_net,
        "E_R_net": E_R_net,
        "E_hops": sum(visits),
        "p_loss_net": 0.0,
    }


def solve_finite_tandem_ctmc(
    lam: float,
    mu1: float,
    K1: int,
    mu2: float,
    K2: int,
    p_fb: float = 0.0,
) -> Dict[str, Any]:
    """Exact CTMC steady-state solver for a 2-station M/M/1/K1 -> M/M/1/K2 loss network.

    Loss-on-full semantics (matching bkitevsim QueueStationLP):
    - External arrivals (rate lam) arriving when n1 == K1 are rejected.
    - Jobs finishing at station 1 (rate mu1) enter station 2 if n2 < K2,
      or are rejected immediately if n2 == K2.
    - Jobs finishing at station 2 (rate mu2) exit with prob (1 - p_fb),
      or feed back to station 1 with prob p_fb (rejected if n1 == K1).
    """
    n_states = (K1 + 1) * (K2 + 1)

    def idx(n1: int, n2: int) -> int:
        return n1 * (K2 + 1) + n2

    Q = [[0.0] * n_states for _ in range(n_states)]

    for n1 in range(K1 + 1):
        for n2 in range(K2 + 1):
            s = idx(n1, n2)
            # 1. External arrival to station 1
            if n1 < K1:
                t = idx(n1 + 1, n2)
                Q[s][t] += lam
                Q[s][s] -= lam
            # 2. Service completion at station 1
            if n1 > 0:
                if n2 < K2:
                    t = idx(n1 - 1, n2 + 1)
                else:
                    # Rejected at full station 2 -> leaves station 1, lost
                    t = idx(n1 - 1, n2)
                Q[s][t] += mu1
                Q[s][s] -= mu1
            # 3. Service completion at station 2
            if n2 > 0:
                # Exit branch
                if 1.0 - p_fb > 0.0:
                    rate_exit = mu2 * (1.0 - p_fb)
                    t = idx(n1, n2 - 1)
                    Q[s][t] += rate_exit
                    Q[s][s] -= rate_exit
                # Feedback branch to station 1
                if p_fb > 0.0:
                    rate_fb = mu2 * p_fb
                    if n1 < K1:
                        t = idx(n1 + 1, n2 - 1)
                    else:
                        t = idx(n1, n2 - 1)
                    Q[s][t] += rate_fb
                    Q[s][s] -= rate_fb

    # Solve Q^T pi = 0 with last row replaced by sum(pi) = 1
    A = [[Q[j][i] for j in range(n_states)] for i in range(n_states)]
    b = [0.0] * n_states
    A[-1] = [1.0] * n_states
    b[-1] = 1.0
    pi = _solve_linear_system(A, b)

    # Marginal & network expectations
    U1 = sum(pi[idx(n1, n2)] for n1 in range(1, K1 + 1) for n2 in range(K2 + 1))
    U2 = sum(pi[idx(n1, n2)] for n1 in range(K1 + 1) for n2 in range(1, K2 + 1))
    E_n1 = sum(n1 * pi[idx(n1, n2)] for n1 in range(K1 + 1) for n2 in range(K2 + 1))
    E_n2 = sum(n2 * pi[idx(n1, n2)] for n1 in range(K1 + 1) for n2 in range(K2 + 1))
    E_nq1 = sum(max(0, n1 - 1) * pi[idx(n1, n2)] for n1 in range(K1 + 1) for n2 in range(K2 + 1))
    E_nq2 = sum(max(0, n2 - 1) * pi[idx(n1, n2)] for n1 in range(K1 + 1) for n2 in range(K2 + 1))

    lam1_total = lam + p_fb * mu2 * U2
    rej1_rate = (
        lam * sum(pi[idx(K1, n2)] for n2 in range(K2 + 1))
        + p_fb * mu2 * sum(pi[idx(K1, n2)] for n2 in range(1, K2 + 1))
    )
    p_B1 = rej1_rate / lam1_total if lam1_total > 0 else 0.0
    lam1_eff = mu1 * U1

    lam2_total = lam1_eff
    rej2_rate = mu1 * sum(pi[idx(n1, K2)] for n1 in range(1, K1 + 1))
    p_B2 = rej2_rate / lam2_total if lam2_total > 0 else 0.0
    lam2_eff = mu2 * U2

    X_net = (1.0 - p_fb) * lam2_eff
    p_loss_net = 1.0 - (X_net / lam) if lam > 0 else 0.0

    return {
        "stations": [
            {
                "name": "S1",
                "lam": lam1_total,
                "lam_eff": lam1_eff,
                "U": U1,
                "p_B": p_B1,
                "E_n": E_n1,
                "E_nq": E_nq1,
                "E_r": E_n1 / lam1_eff if lam1_eff > 0 else 0.0,
                "E_w": E_nq1 / lam1_eff if lam1_eff > 0 else 0.0,
            },
            {
                "name": "S2",
                "lam": lam2_total,
                "lam_eff": lam2_eff,
                "U": U2,
                "p_B": p_B2,
                "E_n": E_n2,
                "E_nq": E_nq2,
                "E_r": E_n2 / lam2_eff if lam2_eff > 0 else 0.0,
                "E_w": E_nq2 / lam2_eff if lam2_eff > 0 else 0.0,
            },
        ],
        "X_net": X_net,
        "E_N_net": E_n1 + E_n2,
        "p_loss_net": p_loss_net,
    }


def solve_closed_visit_ratios(P: Sequence[Sequence[float]], ref_idx: int = 0) -> List[float]:
    """Solve V = V P for a closed irreducible routing matrix with V[ref_idx] = 1."""
    m = len(P)
    A = [
        [(1.0 if i == j else 0.0) - P[j][i] for j in range(m)]
        for i in range(m)
    ]
    b = [0.0] * m
    # Replace equation ref_idx with V[ref_idx] = 1.0
    A[ref_idx] = [1.0 if j == ref_idx else 0.0 for j in range(m)]
    b[ref_idx] = 1.0
    return _solve_linear_system(A, b)


def solve_closed_mva(
    stations: Sequence[StationSpec],
    P: Sequence[Sequence[float]],
    N: int,
    ref_idx: int = 0,
) -> Dict[str, Any]:
    """Exact Mean Value Analysis (MVA, Lecture pe5) for closed queueing networks.

    Supports single-server M/M/1 (fixed-capacity) and M/M/inf (delay) stations.
    """
    m = len(stations)
    for st in stations:
        if not (st.servers == 1 or math.isinf(st.servers)):
            raise ValueError(
                f"Standard MVA supports c=1 or c=inf stations, got c={st.servers} at '{st.name}'"
            )

    visits = solve_closed_visit_ratios(P, ref_idx=ref_idx)
    E_n = [0.0] * m
    E_r = [0.0] * m
    X_ref = 0.0

    for k in range(1, N + 1):
        for i, st in enumerate(stations):
            if math.isinf(st.servers):
                E_r[i] = st.mean_service
            else:
                E_r[i] = st.mean_service * (1.0 + E_n[i])
        denom = sum(visits[i] * E_r[i] for i in range(m))
        X_ref = k / denom
        for i in range(m):
            E_n[i] = X_ref * visits[i] * E_r[i]

    station_results: List[Dict[str, float]] = []
    for i, st in enumerate(stations):
        X_i = X_ref * visits[i]
        if math.isinf(st.servers):
            U_i = E_n[i]  # Matches MMInfStation.summary()["U"] = E[n_s]
            E_nq_i = 0.0
            E_w_i = 0.0
        else:
            U_i = X_i * st.mean_service
            E_nq_i = max(0.0, E_n[i] - U_i)
            E_w_i = max(0.0, E_r[i] - st.mean_service)
        station_results.append({
            "name": st.name,
            "V": visits[i],
            "lam": X_i,
            "U": U_i,
            "p_B": 0.0,
            "E_n": E_n[i],
            "E_nq": E_nq_i,
            "E_r": E_r[i],
            "E_w": E_w_i,
        })

    return {
        "stations": station_results,
        "X_ref": X_ref,
        "E_N_net": float(N),
        "cycle_time_ref": N / X_ref if X_ref > 0 else math.nan,
    }


__all__ = [
    "StationSpec",
    "solve_closed_mva",
    "solve_closed_visit_ratios",
    "solve_finite_tandem_ctmc",
    "solve_open_jackson",
    "solve_traffic_equations",
]
