"""Queueing stations as logical processes: one M/M/c/K engine, six named models.

A station receives ``JOB_ARRIVAL`` events, serves jobs FIFO on ``servers``
parallel servers with exponential service times, holds at most ``capacity``
jobs in the system and answers with ``JOB_DONE`` (or ``JOB_REJECTED`` when
full). ``JOB_CANCEL`` frees a slot early (used for LLM timeouts).

=================  =========  ==========  ===================================
Class              servers c  capacity K  Role in the Zalo bot
=================  =========  ==========  ===================================
MMInfStation       inf        inf         Zalo platform delivers webhooks
MM1KStation        1          K           ingress queue + dispatcher
MM1Station         1          inf         SQLite single writer (chat log)
MMcStation         c          inf         SQLite read-connection pool
MMnnStation        n          n           Cloud LLM API slots (loss system)
MMcKStation        c          K           reply sender to Zalo API (outbox)
=================  =========  ==========  ===================================
"""
from __future__ import annotations

import itertools
import math
import random
from collections import deque
from dataclasses import dataclass, field
from typing import Any, Deque, Dict, Optional

from bkitevsim.core import Event

from .engine import SimLP
from .stats import Tally, TimeAverage

INF = math.inf


class Ev:
    """Event type names shared by all LPs."""

    JOB_ARRIVAL = "JOB_ARRIVAL"
    SERVICE_DONE = "SERVICE_DONE"
    JOB_DONE = "JOB_DONE"
    JOB_REJECTED = "JOB_REJECTED"
    JOB_CANCEL = "JOB_CANCEL"
    LLM_TIMEOUT = "LLM_TIMEOUT"


_job_ids = itertools.count(1)


@dataclass
class Job:
    """A customer travelling through stations (a message, a query or a reply)."""

    kind: str
    msg: Any = None
    reply_to: Optional[int] = None
    job_id: int = field(default_factory=lambda: next(_job_ids))


@dataclass
class StationReply:
    """Payload of ``JOB_DONE`` / ``JOB_REJECTED``."""

    job: Job
    station: str
    ok: bool = True
    rejected: bool = False


class QueueStationLP(SimLP):
    """Generic M/M/c/K station; the six models are thin subclasses."""

    kendall = "M/M/c/K"

    def __init__(self, lp_id: int, name: str, servers: float, capacity: float,
                 mean_service: float, window: tuple, seed: int,
                 downstream: Optional[int] = None, forward_to: Optional[int] = None,
                 reject_to: Optional[int] = None, error_prob: float = 0.0) -> None:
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
        """
        super().__init__(lp_id, name)
        if capacity < servers:
            raise ValueError("capacity K must be >= servers c")
        self.servers = servers
        self.capacity = capacity
        self.mean_service = mean_service
        self.downstream = downstream
        self.forward_to = forward_to
        self.reject_to = reject_to
        self.error_prob = error_prob
        self.rng = random.Random(seed)
        self._queue: Deque[Job] = deque()
        self._in_service: Dict[int, Job] = {}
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

    # ------------------------------------------------------------------ events
    def handle_event(self, event: Event) -> None:
        """Dispatch station events; anything else goes to the default buffer."""
        etype = event.event_type
        if etype == Ev.JOB_ARRIVAL:
            self._on_arrival(event.payload)
        elif etype == Ev.SERVICE_DONE:
            self._on_service_done(event.payload)
        elif etype == Ev.JOB_CANCEL:
            self._on_cancel(event.payload)
        else:
            super().handle_event(event)

    def _in_window(self, t: float) -> bool:
        """Return True when ``t`` lies inside the statistics window."""
        return self.start <= t < self.stop

    def _on_arrival(self, job: Job) -> None:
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
                self.emit(target, Ev.JOB_REJECTED,
                          StationReply(job, self.name, ok=False, rejected=True))
            return
        self.accepted += counted
        self._entered[job.job_id] = t
        if len(self._in_service) < self.servers:
            self._start_service(job)
        else:
            self._queue.append(job)
        self._sample_levels()

    def _start_service(self, job: Job) -> None:
        """Put ``job`` on a free server and schedule its completion."""
        t = self.now
        entered = self._entered[job.job_id]
        if self._in_window(entered):
            self.wait.add(t - entered)
        self._in_service[job.job_id] = job
        service = self.rng.expovariate(1.0 / self.mean_service)
        self.emit(self.lp_id, Ev.SERVICE_DONE, job.job_id, delay=service)

    def _on_service_done(self, job_id: int) -> None:
        """Finish a job, notify the next LP and pull the next queued job."""
        job = self._in_service.pop(job_id, None)
        if job is None:
            return  # completion of a job cancelled earlier: ignore
        self._leave(job_id, cancelled=False)
        ok = not (self.error_prob and self.rng.random() < self.error_prob)
        self.failed += not ok
        if self.forward_to is not None:
            self.emit(self.forward_to, Ev.JOB_ARRIVAL, job)
        else:
            target = self.downstream if self.downstream is not None else job.reply_to
            if target is not None:
                self.emit(target, Ev.JOB_DONE, StationReply(job, self.name, ok=ok))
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
        """Return measured lambda, P_block, rho, L, Lq, W, Wq for the window."""
        # If the run drained before ``stop`` the state is frozen (no pending events),
        # so the levels are integrated over the full window.
        end = max(self.now, self.stop)
        span = self.stop - self.start
        busy = self.n_busy.mean(end)
        rho = busy if math.isinf(self.servers) else busy / self.servers
        return {
            "station": self.name, "kendall": self.kendall,
            "c": self.servers, "K": self.capacity, "mean_service": self.mean_service,
            "arrivals": self.arrivals, "lam": self.arrivals / span if span > 0 else math.nan,
            "p_block": self.rejected / self.arrivals if self.arrivals else 0.0,
            "rho": rho, "L": self.n_system.mean(end), "Lq": self.n_queue.mean(end),
            "W": self.sojourn.mean(), "Wq": self.wait.mean(),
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
