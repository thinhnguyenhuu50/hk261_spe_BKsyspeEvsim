"""Reusable queueing stations implemented as coroutine logical processes.

A station receives ``JOB_ARRIVAL`` events, serves jobs FIFO on ``servers``
parallel servers with exponential service times, holds at most ``capacity``
jobs in the system and answers with ``JOB_DONE`` (or ``JOB_REJECTED`` when
full). ``JOB_CANCEL`` frees a slot early.
"""
from __future__ import annotations

import itertools
import math
import random
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Deque, Dict, List, Optional, Tuple

from bkitevsim.core import BkSysCoLogicalProcess, Event
from .statistics import Tally, TimeAverage

INF = math.inf


class QueueEventType:
    """Event type names used by generic queueing stations."""

    JOB_ARRIVAL = "JOB_ARRIVAL"
    SERVICE_DONE = "SERVICE_DONE"
    JOB_DONE = "JOB_DONE"
    JOB_REJECTED = "JOB_REJECTED"
    JOB_CANCEL = "JOB_CANCEL"


_job_ids = itertools.count(1)


@dataclass
class QueueJob:
    """A generic job travelling through one or more queueing stations."""

    kind: str
    msg: Any = None
    reply_to: Optional[int] = None
    job_id: int = field(default_factory=lambda: next(_job_ids))
    network_entered: Optional[float] = None
    hops: int = 0


@dataclass
class QueueStationReply:
    """Payload of ``JOB_DONE`` / ``JOB_REJECTED``."""

    job: QueueJob
    station: str
    ok: bool = True
    rejected: bool = False


class QueueStationLP(BkSysCoLogicalProcess):
    """Generic M/M/c/K station; the six models are thin subclasses."""

    kendall = "M/M/c/K"

    def __init__(self, lp_id: int, name: str, servers: float, capacity: float,
                 mean_service: float, window: tuple, seed: int,
                 downstream: Optional[int] = None, forward_to: Optional[int] = None,
                 reject_to: Optional[int] = None, error_prob: float = 0.0,
                 routing: Optional[Dict[Optional[int], float]] = None) -> None:
        """Create a station.

        Args:
            lp_id: LP identifier.
            name: Human-readable station name.
            servers: Number of parallel servers c (``math.inf`` allowed).
            capacity: Max jobs in system K, queue + service (``math.inf`` allowed).
            mean_service: Mean exponential service time 1/mu in seconds.
            window: (start, stop) virtual-time window for statistics.
            seed: Seed of this station's private random stream.
            downstream: LP that receives ``JOB_DONE``; ``None`` means ``job.reply_to``.
            forward_to: Next station in tandem; finished jobs arrive there as
                ``JOB_ARRIVAL`` (takes precedence over ``downstream``).
            reject_to: LP told about rejections; ``None`` means ``job.reply_to``.
            error_prob: Probability that a finished job reports a failure.
            routing: Optional probabilistic routing table mapping next station
                ``lp_id`` (or ``None`` for exiting the network) to probability.
                Takes precedence over ``forward_to`` and ``downstream``.
        """
        super().__init__(lp_id)
        self.name = name
        if capacity < servers:
            raise ValueError("capacity K must be >= servers c")
        self.servers = servers
        self.capacity = capacity
        self.mean_service = mean_service
        self.downstream = downstream
        self.forward_to = forward_to
        self.reject_to = reject_to
        self.error_prob = error_prob
        self.routing = routing
        self._routing_cdf: Optional[List[Tuple[float, Optional[int]]]] = None
        if routing is not None:
            self._routing_cdf = self._build_routing_cdf(routing)
        self.rng = random.Random(seed)
        self._queue: Deque[QueueJob] = deque()
        self._in_service: Dict[int, QueueJob] = {}
        self._entered: Dict[int, float] = {}
        # Statistics: arrivals/accepted/rejected count only the window;
        # total_* and completed/cancelled/failed count the whole run.
        self.start, self.stop = window
        self.arrivals = self.accepted = self.rejected = 0
        self.total_arrivals = self.total_rejected = 0
        self.completed = self.cancelled = self.failed = 0
        self.n_system = TimeAverage(self.start, self.stop)
        self.n_queue = TimeAverage(self.start, self.stop)
        self.n_busy = TimeAverage(self.start, self.stop)
        self.wait = Tally()
        self.sojourn = Tally()

    @property
    def now(self) -> float:
        """Return the associated event loop's current virtual time."""
        return self._event_loop.current_time if self._event_loop else 0.0

    def emit(self, receiver: int, event_type: str, payload: Any = None,
             delay: float = 0.0) -> Event:
        """Schedule an event after a virtual-time delay."""
        if delay < 0 or math.isnan(delay):
            raise ValueError(f"invalid delay {delay}")
        if self._event_loop is None:
            raise RuntimeError("Event loop not set")

        event = Event(
            timestamp=self.now + delay,
            sender_id=self.lp_id,
            receiver_id=receiver,
            event_type=event_type,
            payload=payload,
        )
        if event.timestamp > self._event_loop.end_time:
            self._event_loop.stats["dropped_after_end"] = (
                self._event_loop.stats.get("dropped_after_end", 0) + 1
            )
            return event
        self.send_event(event)
        return event

    async def coroutine_run(self) -> None:
        """Queue stations process work only when their events are delivered."""
        return None

    # ------------------------------------------------------------------ events
    def handle_event(self, event: Event) -> None:
        """Dispatch station events; anything else goes to the default buffer."""
        etype = event.event_type
        if etype == QueueEventType.JOB_ARRIVAL:
            self._on_arrival(event.payload)
        elif etype == QueueEventType.SERVICE_DONE:
            self._on_service_done(event.payload)
        elif etype == QueueEventType.JOB_CANCEL:
            self._on_cancel(event.payload)
        else:
            super().handle_event(event)

    def _in_window(self, t: float) -> bool:
        """Return True when ``t`` lies inside the statistics window."""
        return self.start <= t < self.stop

    def _on_arrival(self, job: QueueJob) -> None:
        """Admit the job (serve or queue it) or reject it when K jobs are present."""
        t = self.now
        counted = self._in_window(t)
        self.arrivals += counted
        self.total_arrivals += 1
        if len(self._queue) + len(self._in_service) >= self.capacity:
            self.rejected += counted
            self.total_rejected += 1
            target = self.reject_to if self.reject_to is not None else job.reply_to
            if target is not None:
                self.emit(target, QueueEventType.JOB_REJECTED,
                          QueueStationReply(job, self.name, ok=False, rejected=True))
            return
        self.accepted += counted
        self._entered[job.job_id] = t
        if len(self._in_service) < self.servers:
            self._start_service(job)
        else:
            self._queue.append(job)
        self._sample_levels()

    def _start_service(self, job: QueueJob) -> None:
        """Put ``job`` on a free server and schedule its completion."""
        t = self.now
        entered = self._entered[job.job_id]
        if self._in_window(entered):
            self.wait.add(t - entered)
        self._in_service[job.job_id] = job
        service = self.rng.expovariate(1.0 / self.mean_service)
        self.emit(self.lp_id, QueueEventType.SERVICE_DONE, job.job_id, delay=service)

    @staticmethod
    def _build_routing_cdf(
        routing: Dict[Optional[int], float],
    ) -> List[Tuple[float, Optional[int]]]:
        """Validate a probabilistic routing dict and build its cumulative table."""
        total = 0.0
        cdf: List[Tuple[float, Optional[int]]] = []
        for dest, prob in routing.items():
            if math.isnan(prob) or prob < 0.0 or prob > 1.0 + 1e-9:
                raise ValueError(f"invalid routing probability {prob} for dest {dest}")
            if prob > 0.0:
                total += prob
                cdf.append((total, dest))
        if total > 1.0 + 1e-9:
            raise ValueError(f"routing probabilities sum to {total:.6f} > 1.0")
        if total < 1.0 - 1e-12:
            cdf.append((1.0, None))
        elif cdf:
            cdf[-1] = (1.0, cdf[-1][1])
        else:
            cdf.append((1.0, None))
        return cdf

    def _select_next_hop(self) -> Optional[int]:
        """Sample the next station LP id (or None to exit) from ``_routing_cdf``."""
        assert self._routing_cdf is not None
        u = self.rng.random()
        for threshold, dest in self._routing_cdf:
            if u < threshold:
                return dest
        return self._routing_cdf[-1][1]

    def _on_service_done(self, job_id: int) -> None:
        """Finish a job, notify the next LP and pull the next queued job."""
        job = self._in_service.pop(job_id, None)
        if job is None:
            return  # completion of a job cancelled earlier: ignore
        self._leave(job_id, cancelled=False)
        job.hops += 1
        ok = not (self.error_prob and self.rng.random() < self.error_prob)
        self.failed += not ok
        if self._routing_cdf is not None:
            next_lp = self._select_next_hop()
            if next_lp is not None:
                self.emit(next_lp, QueueEventType.JOB_ARRIVAL, job)
            else:
                target = self.downstream if self.downstream is not None else job.reply_to
                if target is not None:
                    self.emit(target, QueueEventType.JOB_DONE,
                              QueueStationReply(job, self.name, ok=ok))
        elif self.forward_to is not None:
            self.emit(self.forward_to, QueueEventType.JOB_ARRIVAL, job)
        else:
            target = self.downstream if self.downstream is not None else job.reply_to
            if target is not None:
                self.emit(target, QueueEventType.JOB_DONE,
                          QueueStationReply(job, self.name, ok=ok))
        self._serve_next()

    def _on_cancel(self, job_id: int) -> None:
        """Abort a job in service or remove it from the queue."""
        if self._in_service.pop(job_id, None) is not None:
            self._leave(job_id, cancelled=True)
            self._serve_next()
            return
        for job in self._queue:
            if job.job_id == job_id:
                self._queue.remove(job)
                self._leave(job_id, cancelled=True)
                self._sample_levels()
                return

    def _leave(self, job_id: int, cancelled: bool) -> None:
        """Record the departure of ``job_id`` (completed or cancelled)."""
        entered = self._entered.pop(job_id)
        if cancelled:
            self.cancelled += 1
        else:
            self.completed += 1
        if self._in_window(entered):
            self.sojourn.add(self.now - entered)

    def _serve_next(self) -> None:
        """Start the head-of-line job if a server is free, then sample levels."""
        if self._queue and len(self._in_service) < self.servers:
            self._start_service(self._queue.popleft())
        self._sample_levels()

    def _sample_levels(self) -> None:
        """Update the time-weighted number in system, in queue and busy servers."""
        t = self.now
        busy = len(self._in_service)
        queued = len(self._queue)
        self.n_busy.update(t, busy)
        self.n_queue.update(t, queued)
        self.n_system.update(t, busy + queued)

    # ----------------------------------------------------------------- results
    @property
    def in_system(self) -> int:
        """Return the number of jobs currently queued or in service."""
        return len(self._queue) + len(self._in_service)

    def summary(self) -> Dict[str, Any]:
        """Return measured lambda, p_B, U, E[n], E[nq], E[r], E[w] for the window."""
        # If the run drained before ``stop`` the state is frozen (no pending events),
        # so the levels are integrated over the full window.
        end = max(self.now, self.stop)
        span = self.stop - self.start
        busy = self.n_busy.mean(end)
        U = busy if math.isinf(self.servers) else busy / self.servers
        p_B = self.rejected / self.arrivals if self.arrivals else 0.0
        E_n = self.n_system.mean(end)
        E_nq = self.n_queue.mean(end)
        E_r = self.sojourn.mean()
        E_w = self.wait.mean()
        return {
            "station": self.name, "kendall": self.kendall,
            "c": self.servers, "K": self.capacity, "mean_service": self.mean_service,
            "arrivals": self.arrivals, "lam": self.arrivals / span if span > 0 else math.nan,
            "p_B": p_B,
            "U": U,
            "E_n": E_n,
            "E_nq": E_nq,
            "E_r": E_r,
            "E_w": E_w,
            "accepted": self.accepted, "rejected": self.rejected,
            "total_arrivals": self.total_arrivals, "total_rejected": self.total_rejected,
            "completed": self.completed, "cancelled": self.cancelled,
            "failed": self.failed, "in_system_end": self.in_system,
        }


class MM1Station(QueueStationLP):
    """M/M/1: one server, unbounded FIFO queue."""

    kendall = "M/M/1"

    def __init__(self, lp_id: int, name: str, mean_service: float, **kw: Any) -> None:
        """Create an M/M/1 station."""
        super().__init__(lp_id, name, 1, INF, mean_service, **kw)


class MM1KStation(QueueStationLP):
    """M/M/1/K: one server, at most K jobs in the system."""

    kendall = "M/M/1/K"

    def __init__(self, lp_id: int, name: str, capacity: int, mean_service: float,
                 **kw: Any) -> None:
        """Create an M/M/1/K station."""
        super().__init__(lp_id, name, 1, capacity, mean_service, **kw)


class MMInfStation(QueueStationLP):
    """M/M/inf: every job gets its own server (pure delay)."""

    kendall = "M/M/inf"

    def __init__(self, lp_id: int, name: str, mean_service: float, **kw: Any) -> None:
        """Create an M/M/inf station."""
        super().__init__(lp_id, name, INF, INF, mean_service, **kw)


class MMnnStation(QueueStationLP):
    """M/M/n/n: n servers, no waiting room (Erlang loss system)."""

    kendall = "M/M/n/n"

    def __init__(self, lp_id: int, name: str, servers: int, mean_service: float,
                 **kw: Any) -> None:
        """Create an M/M/n/n station."""
        super().__init__(lp_id, name, servers, servers, mean_service, **kw)


class MMcStation(QueueStationLP):
    """M/M/c: c servers, unbounded FIFO queue."""

    kendall = "M/M/c"

    def __init__(self, lp_id: int, name: str, servers: int, mean_service: float,
                 **kw: Any) -> None:
        """Create an M/M/c station."""
        super().__init__(lp_id, name, servers, INF, mean_service, **kw)


class MMcKStation(QueueStationLP):
    """M/M/c/K: c servers, at most K jobs in the system."""

    kendall = "M/M/c/K"

    def __init__(self, lp_id: int, name: str, servers: int, capacity: int,
                 mean_service: float, **kw: Any) -> None:
        """Create an M/M/c/K station."""
        super().__init__(lp_id, name, servers, capacity, mean_service, **kw)
__all__ = [
    "INF",
    "MM1KStation",
    "MM1Station",
    "MMcKStation",
    "MMcStation",
    "MMInfStation",
    "MMnnStation",
    "QueueEventType",
    "QueueJob",
    "QueueStationLP",
    "QueueStationReply",
    "Tally",
    "TimeAverage",
]
