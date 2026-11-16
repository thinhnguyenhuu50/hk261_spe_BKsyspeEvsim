"""Application LPs: Zalo groups (source and sink) and the asynchronous bot core.

The bot core mirrors the real asyncio bot running on the Raspberry Pi:

* every dispatched message is logged with a fire-and-forget write and, if it
  is a command, handled by its own task (``asyncio.create_task``), so the
  dispatcher never waits for a slow command;
* DB and LLM calls are non-blocking requests whose results come back as
  events and resolve an ``asyncio.Future`` the task is awaiting;
* ``/tomtat`` runs two DB reads concurrently with ``asyncio.gather``;
* the LLM call has a timeout in *virtual* time (a self-sent ``LLM_TIMEOUT``
  event), after which the request is cancelled and its slot freed;
* replies are queued to the sender without waiting (non-blocking put).
"""
from __future__ import annotations

import asyncio
import logging
import math
import random
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Set

from bkitevsim.core import Event

from .config import COMMANDS, BotConfig
from .engine import SimLP
from .stats import percentile
from .stations import Ev, Job, StationReply

logger = logging.getLogger(__name__)

OUTCOMES = ("answered", "llm_busy", "llm_timeout", "llm_error",
            "dropped_ingress", "dropped_outbox", "logged", "pending")


class LlmBusyError(Exception):
    """All LLM slots are taken (M/M/n/n blocking)."""


class LlmTimeoutError(Exception):
    """The LLM did not answer within ``llm_timeout`` seconds of virtual time."""


class LlmApiError(Exception):
    """The LLM API answered with an error (HTTP 429/5xx)."""


@dataclass
class ChatMessage:
    """One message posted in a Zalo group."""

    msg_id: int
    cmd: str
    group_id: int
    t_sent: float
    outcome: str = "pending"
    t_reply: float = math.nan


class BotMetrics:
    """End-to-end metrics: response time and loss per command class."""

    def __init__(self, window: tuple) -> None:
        """Track messages sent inside ``window`` = (start, stop)."""
        self.start, self.stop = window
        self.messages: List[ChatMessage] = []

    def on_sent(self, msg: ChatMessage) -> None:
        """Register a new message if it was sent inside the window."""
        if self.start <= msg.t_sent < self.stop:
            self.messages.append(msg)

    @staticmethod
    def final_outcome(msg: ChatMessage) -> str:
        """Return the outcome, or ``pending`` if the reply was never delivered."""
        needs_reply = msg.outcome in ("answered", "llm_busy", "llm_timeout", "llm_error")
        if needs_reply and math.isnan(msg.t_reply):
            return "pending"
        return msg.outcome

    def summary(self) -> Dict[str, Any]:
        """Return per-class and overall response time, loss ratio and goodput."""
        span = self.stop - self.start
        per_class: Dict[str, Dict[str, Any]] = {}
        final = [(m, self.final_outcome(m)) for m in self.messages]
        for cmd in COMMANDS:
            msgs = [(m, o) for m, o in final if m.cmd == cmd]
            ok = [m.t_reply - m.t_sent for m, o in msgs if o == "answered"]
            outcomes = {name: sum(o == name for _, o in msgs) for name in OUTCOMES}
            per_class[cmd] = {
                "n": len(msgs),
                "outcomes": {k: v for k, v in outcomes.items() if v},
                "loss": (1 - outcomes["answered"] / len(msgs)) if msgs and cmd != "chat" else 0.0,
                "rt_mean": sum(ok) / len(ok) if ok else math.nan,
                "rt_p95": percentile(ok, 95),
            }
        commands = [(m, o) for m, o in final if m.cmd != "chat"]
        answered = sum(o == "answered" for _, o in commands)
        dropped_in = sum(o == "dropped_ingress" for _, o in final)
        return {
            "messages": len(final),
            "commands": len(commands),
            "loss_ratio": 1 - answered / len(commands) if commands else 0.0,
            "ingress_drop_ratio": dropped_in / len(final) if final else 0.0,
            "goodput": answered / span,
            "pending": sum(o == "pending" for _, o in final),
            "per_class": per_class,
        }


class ZaloGroupsLP(SimLP):
    """Group members: Poisson source of messages and sink of the bot's replies."""

    def __init__(self, lp_id: int, cfg: BotConfig, platform_lp: int,
                 metrics: BotMetrics, seed: int) -> None:
        """Create the source; messages go first to the Zalo platform LP."""
        super().__init__(lp_id, "zalo-groups")
        self.cfg = cfg
        self.platform_lp = platform_lp
        self.metrics = metrics
        self.rng = random.Random(seed)
        self._cmds = list(cfg.command_mix)
        self._weights = [cfg.command_mix[c] for c in self._cmds]
        self.sent = 0

    async def coroutine_run(self) -> None:
        """Generate Poisson arrivals by awaiting exponential gaps in virtual time."""
        lam = self.cfg.arrival_rate
        while True:
            gap = self.rng.expovariate(lam)
            if self.now + gap >= self.cfg.horizon:
                break
            await self.advance_time(gap)  # suspends this coroutine, not the simulator
            self.sent += 1
            msg = ChatMessage(msg_id=self.sent,
                              cmd=self.rng.choices(self._cmds, self._weights)[0],
                              group_id=self.rng.randrange(self.cfg.n_groups),
                              t_sent=self.now)
            self.metrics.on_sent(msg)
            self.emit(self.platform_lp, Ev.JOB_ARRIVAL, Job("msg", msg))
        logger.info("t=%.3f groups: stopped after %d messages", self.now, self.sent)

    def handle_event(self, event: Event) -> None:
        """Record a delivered reply or a message lost at ingress/outbox."""
        reply: StationReply = event.payload
        msg: ChatMessage = reply.job.msg
        if event.event_type == Ev.JOB_DONE:
            msg.t_reply = self.now
            logger.info("t=%.3f group %d got reply to #%d /%s (%s) after %.3fs",
                        self.now, msg.group_id, msg.msg_id, msg.cmd, msg.outcome,
                        self.now - msg.t_sent)
        elif event.event_type == Ev.JOB_REJECTED:
            msg.outcome = "dropped_ingress" if reply.job.kind == "msg" else "dropped_outbox"
            logger.info("t=%.3f message #%d lost at %s", self.now, msg.msg_id, reply.station)
        else:
            super().handle_event(event)


class ZaloBotCoreLP(SimLP):
    """The asyncio bot: one task per command, futures resolved by station replies."""

    def __init__(self, lp_id: int, cfg: BotConfig, writer_lp: int, db_lp: int,
                 llm_lp: int, sender_lp: int) -> None:
        """Create the bot core wired to its back-end stations."""
        super().__init__(lp_id, "bot-core")
        self.cfg = cfg
        self.writer_lp = writer_lp
        self.db_lp = db_lp
        self.llm_lp = llm_lp
        self.sender_lp = sender_lp
        self._pending: Dict[int, asyncio.Future] = {}
        self._tasks: Set[asyncio.Task] = set()
        self.dispatched: Dict[str, int] = {cmd: 0 for cmd in COMMANDS}
        self.lifecycle = {"tasks_created": 0, "tasks_done": 0, "tasks_failed": 0,
                          "tasks_cancelled": 0, "requests": 0, "late_replies": 0,
                          "timeouts": 0, "cancels_sent": 0, "gathers": 0}

    # --------------------------------------------------------------- coroutine
    async def coroutine_run(self) -> None:
        """Supervisor coroutine: log a heartbeat until arrivals stop."""
        logger.info("t=%.3f bot online", self.now)
        while self.now + self.cfg.heartbeat < self.cfg.horizon:
            await self.advance_time(self.cfg.heartbeat)
            logger.info("t=%.3f heartbeat: %d command tasks in flight, %d pending requests",
                        self.now, len(self._tasks), len(self._pending))

    # ----------------------------------------------------------------- events
    def handle_event(self, event: Event) -> None:
        """Route dispatched messages, station replies and timeouts."""
        etype = event.event_type
        if etype in (Ev.JOB_DONE, Ev.JOB_REJECTED):
            reply: StationReply = event.payload
            if reply.job.kind == "msg":
                self._on_dispatched(reply.job.msg)
            else:
                self._resolve(reply)
        elif etype == Ev.LLM_TIMEOUT:
            self._on_timeout(event.payload)
        else:
            super().handle_event(event)

    def _on_dispatched(self, msg: ChatMessage) -> None:
        """Log the message without waiting and spawn a task if it is a command."""
        self.dispatched[msg.cmd] += 1
        self.emit(self.writer_lp, Ev.JOB_ARRIVAL, Job("log", msg))  # fire-and-forget
        if msg.cmd == "chat":
            msg.outcome = "logged"
            return
        task = asyncio.get_running_loop().create_task(
            self._handle_command(msg), name=f"msg-{msg.msg_id}")
        self._tasks.add(task)
        task.add_done_callback(self._on_task_done)
        self.lifecycle["tasks_created"] += 1
        logger.info("t=%.3f dispatched #%d /%s -> task created (%d in flight)",
                    self.now, msg.msg_id, msg.cmd, len(self._tasks))

    def _resolve(self, reply: StationReply) -> None:
        """Complete the future of a DB/LLM request (result or exception)."""
        future = self._pending.pop(reply.job.job_id, None)
        if future is None or future.done():
            self.lifecycle["late_replies"] += 1  # e.g. LLM answer after a timeout
            return
        logger.info("t=%.3f #%d %s %s -> future resolved", self.now, reply.job.msg.msg_id,
                    reply.job.kind, "REJECTED" if reply.rejected else
                    ("ok" if reply.ok else "ERROR"))
        if reply.rejected:
            future.set_exception(LlmBusyError(reply.station))
        elif not reply.ok:
            future.set_exception(LlmApiError(reply.station))
        else:
            future.set_result(reply)

    def _on_timeout(self, job_id: int) -> None:
        """Fail the waiting LLM future and cancel the request to free its slot."""
        future = self._pending.pop(job_id, None)
        if future is None or future.done():
            return  # the answer arrived first
        self.lifecycle["timeouts"] += 1
        logger.info("t=%.3f LLM job %d timed out -> cancel request", self.now, job_id)
        future.set_exception(LlmTimeoutError(f"job {job_id}"))
        self.emit(self.llm_lp, Ev.JOB_CANCEL, job_id)
        self.lifecycle["cancels_sent"] += 1

    def _on_task_done(self, task: asyncio.Task) -> None:
        """Track task completion, failure and cancellation."""
        self._tasks.discard(task)
        if task.cancelled():
            self.lifecycle["tasks_cancelled"] += 1
        elif task.exception() is not None:
            self.lifecycle["tasks_failed"] += 1
            logger.error("task %s failed: %r", task.get_name(), task.exception())
        else:
            self.lifecycle["tasks_done"] += 1

    # ------------------------------------------------------- async operations
    def _request(self, station_lp: int, kind: str, msg: ChatMessage) -> tuple:
        """Send a non-blocking request and return (job, future) for its result."""
        job = Job(kind, msg, reply_to=self.lp_id)
        future = asyncio.get_running_loop().create_future()
        self._pending[job.job_id] = future
        self.lifecycle["requests"] += 1
        self.emit(station_lp, Ev.JOB_ARRIVAL, job)
        logger.info("t=%.3f #%d sent %s request (task awaits its future)",
                    self.now, msg.msg_id, kind)
        return job, future

    async def db_query(self, msg: ChatMessage, what: str) -> StationReply:
        """Run one read query on the DB pool (M/M/c) and await its result."""
        _, future = self._request(self.db_lp, f"db:{what}", msg)
        return await future

    async def llm_call(self, msg: ChatMessage) -> StationReply:
        """Call the Cloud LLM (M/M/n/n) with a virtual-time timeout."""
        job, future = self._request(self.llm_lp, "llm", msg)
        self.emit(self.lp_id, Ev.LLM_TIMEOUT, job.job_id, delay=self.cfg.llm_timeout)
        return await future

    async def _ask_llm(self, msg: ChatMessage) -> str:
        """Call the LLM and map each failure mode to a fallback outcome."""
        try:
            await self.llm_call(msg)
            return "answered"
        except LlmBusyError:
            return "llm_busy"
        except LlmTimeoutError:
            return "llm_timeout"
        except LlmApiError:
            return "llm_error"

    async def _handle_command(self, msg: ChatMessage) -> None:
        """Handle one command end to end, then queue the reply without waiting."""
        if msg.cmd == "help":
            outcome = "answered"  # static text, no I/O
        elif msg.cmd == "tra":
            await self.db_query(msg, "lookup")
            outcome = "answered"
        elif msg.cmd == "ask":
            outcome = await self._ask_llm(msg)
        elif msg.cmd == "tomtat":
            self.lifecycle["gathers"] += 1
            # Recent history and group profile are independent reads: run both at once.
            await asyncio.gather(self.db_query(msg, "history"),
                                 self.db_query(msg, "profile"))
            outcome = await self._ask_llm(msg)
        else:
            raise ValueError(f"unknown command {msg.cmd}")
        msg.outcome = outcome
        logger.info("t=%.3f #%d /%s finished (%s) -> reply queued", self.now,
                    msg.msg_id, msg.cmd, outcome)
        self.emit(self.sender_lp, Ev.JOB_ARRIVAL, Job("reply", msg))  # non-blocking put

    def summary(self) -> Optional[Dict[str, Any]]:
        """Return task/future lifecycle counters."""
        out = dict(self.lifecycle)
        out["dispatched"] = dict(self.dispatched)
        out["tasks_in_flight"] = len(self._tasks)
        out["pending_futures"] = len(self._pending)
        return out
