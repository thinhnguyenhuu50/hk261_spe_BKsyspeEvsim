"""Reusable queueing-network components and constraint validators for bkitevsim.

Provides:
- ``NetworkSourceLP``: Poisson external arrival generator that stamps
  ``job.network_entered`` for end-to-end sojourn measurement.
- ``NetworkSinkLP``: Collects exiting ``JOB_DONE`` and ``JOB_REJECTED`` events
  and tracks network-wide throughput, loss probability, hops, and E[R_net].
- ``ClosedNetworkSeederLP``: Injects a fixed population of N jobs at t = 0 for
  closed queueing networks (Gordon-Newell / MVA).
- ``validate_network_constraints``: Anti-bugging validator for routing matrices,
  open/closed structural constraints, and LadderQueue bucket_width safety.
"""
from __future__ import annotations

import math
import random
from typing import Any, Dict, List, Optional, Sequence, Tuple

from bkitevsim.core import BkSysCoLogicalProcess, Event
from .queueing import QueueEventType, QueueJob, QueueStationReply
from .statistics import Tally


class NetworkSourceLP(BkSysCoLogicalProcess):
    """Poisson external arrival source feeding an entry station of a network."""

    def __init__(
        self,
        lp_id: int,
        entry_station_id: int,
        sink_id: int,
        arrival_rate: float,
        horizon: float,
        window: Tuple[float, float],
        seed: int,
        kind: str = "net-job",
    ) -> None:
        super().__init__(lp_id)
        if arrival_rate < 0.0 or math.isnan(arrival_rate):
            raise ValueError(f"invalid arrival_rate {arrival_rate}")
        self.entry_station_id = entry_station_id
        self.sink_id = sink_id
        self.arrival_rate = arrival_rate
        self.horizon = horizon
        self.start, self.stop = window
        self.rng = random.Random(seed)
        self.kind = kind
        self.generated = 0
        self.window_generated = 0

    @property
    def now(self) -> float:
        return self._event_loop.current_time if self._event_loop else 0.0

    def _in_window(self, t: float) -> bool:
        return self.start <= t < self.stop

    async def coroutine_run(self) -> None:
        """Emit Poisson arrivals until ``horizon``."""
        if self.arrival_rate <= 0.0:
            return
        while True:
            gap = self.rng.expovariate(self.arrival_rate)
            if self._event_loop is None or self.now + gap >= self.horizon:
                break
            await self.advance_time(gap)
            t = self.now
            self.generated += 1
            if self._in_window(t):
                self.window_generated += 1
            job = QueueJob(
                kind=self.kind,
                reply_to=self.sink_id,
                network_entered=t,
            )
            self.send_event(
                Event(
                    timestamp=t,
                    sender_id=self.lp_id,
                    receiver_id=self.entry_station_id,
                    event_type=QueueEventType.JOB_ARRIVAL,
                    payload=job,
                )
            )


class NetworkSinkLP(BkSysCoLogicalProcess):
    """Collects exiting and rejected jobs to measure end-to-end network stats."""

    def __init__(
        self,
        lp_id: int,
        window: Tuple[float, float],
    ) -> None:
        super().__init__(lp_id)
        self.start, self.stop = window
        self.completed = 0
        self.rejected = 0
        self.window_completed = 0
        self.window_rejected = 0
        self.window_departed_at = 0
        self.sojourn = Tally()
        self.hops = Tally()

    @property
    def now(self) -> float:
        return self._event_loop.current_time if self._event_loop else 0.0

    def _in_window(self, t: float) -> bool:
        return self.start <= t < self.stop

    async def coroutine_run(self) -> None:
        return None

    def handle_event(self, event: Event) -> None:
        if event.event_type == QueueEventType.JOB_DONE:
            reply: QueueStationReply = event.payload
            self.completed += 1
            t = self.now
            if self._in_window(t):
                self.window_departed_at += 1
            entered = reply.job.network_entered
            if entered is not None and self._in_window(entered):
                self.window_completed += 1
                self.sojourn.add(t - entered)
                self.hops.add(float(reply.job.hops))
        elif event.event_type == QueueEventType.JOB_REJECTED:
            reply = event.payload
            self.rejected += 1
            entered = reply.job.network_entered
            if entered is not None and self._in_window(entered):
                self.window_rejected += 1
        else:
            super().handle_event(event)

    def summary(self) -> Dict[str, Any]:
        span = self.stop - self.start
        X_net = self.window_completed / span if span > 0 else math.nan
        total_window = self.window_completed + self.window_rejected
        p_loss_net = self.window_rejected / total_window if total_window > 0 else 0.0
        return {
            "completed": self.completed,
            "rejected": self.rejected,
            "window_completed": self.window_completed,
            "window_rejected": self.window_rejected,
            "window_departed_at": self.window_departed_at,
            "X_net": X_net,
            "p_loss_net": p_loss_net,
            "E_R_net": self.sojourn.mean(),
            "E_hops": self.hops.mean(),
        }


class ClosedNetworkSeederLP(BkSysCoLogicalProcess):
    """Injects a fixed population of N jobs at t=0 for a closed queueing network."""

    def __init__(
        self,
        lp_id: int,
        initial_jobs: Dict[int, int],
        kind: str = "closed-job",
    ) -> None:
        super().__init__(lp_id)
        if not initial_jobs or any(cnt < 0 for cnt in initial_jobs.values()):
            raise ValueError("initial_jobs must map station lp_id to non-negative counts")
        self.initial_jobs = dict(initial_jobs)
        self.kind = kind
        self.seeded = 0

    async def coroutine_run(self) -> None:
        for station_id, count in self.initial_jobs.items():
            for _ in range(count):
                self.seeded += 1
                job = QueueJob(kind=self.kind, reply_to=None, network_entered=0.0)
                self.send_event(
                    Event(
                        timestamp=0.0,
                        sender_id=self.lp_id,
                        receiver_id=station_id,
                        event_type=QueueEventType.JOB_ARRIVAL,
                        payload=job,
                    )
                )


def _solve_linear_system(A: List[List[float]], b: List[float]) -> List[float]:
    """Solve A x = b via Gaussian elimination with partial pivoting."""
    n = len(b)
    M = [row[:] + [b[i]] for i, row in enumerate(A)]
    for col in range(n):
        pivot = max(range(col, n), key=lambda r: abs(M[r][col]))
        if abs(M[pivot][col]) < 1e-12:
            raise ValueError("Singular matrix: routing matrix P has no exit path (rho(P) >= 1)")
        if pivot != col:
            M[col], M[pivot] = M[pivot], M[col]
        diag = M[col][col]
        for j in range(col, n + 1):
            M[col][j] /= diag
        for r in range(n):
            if r != col and abs(M[r][col]) > 0.0:
                factor = M[r][col]
                for j in range(col, n + 1):
                    M[r][j] -= factor * M[col][j]
    return [M[i][n] for i in range(n)]


def validate_network_constraints(
    routing_matrix: Sequence[Sequence[float]],
    *,
    gamma: Optional[Sequence[float]] = None,
    servers: Optional[Sequence[float]] = None,
    capacities: Optional[Sequence[float]] = None,
    service_rates: Optional[Sequence[float]] = None,
    is_closed: bool = False,
    total_jobs: int = 0,
    end_time: Optional[float] = None,
    bucket_width: Optional[float] = None,
    num_buckets: int = 1024,
) -> Dict[str, Any]:
    """Validate structural, mathematical, and engine constraints for a queueing network.

    Raises ``ValueError`` if any hard constraint is violated.
    Returns a dict with derived diagnostics (effective traffic rates ``lambdas``,
    per-station nominal utilizations ``rhos``, and ``is_jackson`` flag).
    """
    m = len(routing_matrix)
    if m == 0:
        raise ValueError("Network must contain at least one station")
    for i, row in enumerate(routing_matrix):
        if len(row) != m:
            raise ValueError(f"Routing matrix must be square ({m}x{m}), got row {i} of length {len(row)}")
        row_sum = 0.0
        for j, p in enumerate(row):
            if math.isnan(p) or p < -1e-12 or p > 1.0 + 1e-9:
                raise ValueError(f"Invalid routing probability P[{i}][{j}] = {p}")
            row_sum += p
        if is_closed:
            if abs(row_sum - 1.0) > 1e-9:
                raise ValueError(
                    f"Closed network requires row sums == 1.0, got sum(P[{i}]) = {row_sum:.6f}"
                )
        else:
            if row_sum > 1.0 + 1e-9:
                raise ValueError(
                    f"Open network requires row sums <= 1.0, got sum(P[{i}]) = {row_sum:.6f}"
                )

    if end_time is not None and bucket_width is not None:
        if bucket_width <= 0.0:
            raise ValueError(f"bucket_width must be > 0, got {bucket_width}")
        if end_time / bucket_width >= num_buckets:
            raise ValueError(
                f"LadderQueue wrap-around risk: end_time/bucket_width = "
                f"{end_time / bucket_width:.1f} >= num_buckets ({num_buckets}). "
                f"Set bucket_width >= {end_time / (num_buckets - 24):.6f}."
            )

    if is_closed:
        if total_jobs <= 0:
            raise ValueError(f"Closed network requires total_jobs > 0, got {total_jobs}")
        if gamma is not None and any(g > 0.0 for g in gamma):
            raise ValueError("Closed network cannot have positive external arrivals gamma")
        if capacities is not None:
            for i, cap in enumerate(capacities):
                if cap < total_jobs:
                    raise ValueError(
                        f"Closed network station {i} has capacity K={cap} < N={total_jobs}, "
                        f"which would leak jobs via loss-on-full"
                    )
        return {"is_closed": True, "is_jackson": True, "total_jobs": total_jobs}

    # Open network checks
    if gamma is None or len(gamma) != m:
        raise ValueError("Open network requires external arrival vector gamma of length M")
    if any(g < 0.0 or math.isnan(g) for g in gamma):
        raise ValueError("External arrival rates gamma must be non-negative")
    if sum(gamma) <= 0.0:
        raise ValueError("Open network requires at least one positive external arrival rate")

    # Solve traffic equations (I - P^T) lambda = gamma
    A = [
        [(1.0 if i == j else 0.0) - routing_matrix[j][i] for j in range(m)]
        for i in range(m)
    ]
    lambdas = _solve_linear_system(A, list(gamma))
    if any(lam < -1e-9 or not math.isfinite(lam) for lam in lambdas):
        raise ValueError(
            f"Open network routing matrix is not substochastic/absorbing (rho(P) >= 1): lambdas={lambdas}"
        )
    lambdas = [max(0.0, lam) for lam in lambdas]

    is_jackson = True
    rhos: List[float] = []
    if servers is not None and service_rates is not None and capacities is not None:
        for i in range(m):
            c_i = servers[i]
            mu_i = service_rates[i]
            K_i = capacities[i]
            if math.isfinite(K_i):
                is_jackson = False
            rho_i = 0.0 if math.isinf(c_i) else lambdas[i] / (c_i * mu_i)
            rhos.append(rho_i)
            if math.isinf(K_i) and math.isfinite(c_i) and rho_i >= 1.0:
                raise ValueError(
                    f"Unstable infinite-buffer station {i}: lambda={lambdas[i]:.4f} >= "
                    f"c*mu={c_i * mu_i:.4f} (rho={rho_i:.4f} >= 1)"
                )

    return {
        "is_closed": False,
        "is_jackson": is_jackson,
        "lambdas": lambdas,
        "rhos": rhos,
    }


__all__ = [
    "ClosedNetworkSeederLP",
    "NetworkSinkLP",
    "NetworkSourceLP",
    "validate_network_constraints",
]
