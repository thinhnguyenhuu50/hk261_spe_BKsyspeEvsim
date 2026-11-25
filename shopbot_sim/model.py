"""Application LPs of the shop chatbot: the chat sessions and the asynchronous bot.

The five operations of design Figure 1.1 are queueing stations from
``bkitevsim.models`` (wired in :mod:`shopbot_sim.network`). The two LPs in
this module drive them. Like ``scenarios/coroutine_network_sim.py``, events
arrive through ``handle_event`` and leave through ``send_event``, and no LP
ever blocks:

* :class:`ChatSessionsLP` is the customer and staff side. One coroutine per
  chat session (``asyncio.gather``) sends Poisson messages and receives the
  answers shown in the chat.
* :class:`ShopBotLP` is the platform. It hands each message to the
  Classifier and returns at once. A normal message is then written to the
  database (fire-and-forget). Each ``/ask`` question gets its own task in an
  ``asyncio.TaskGroup``. The task awaits one future per station call, loops
  between LLM and Read Database, shows the answer (Reply) and stores it
  (Write Database) without waiting.
"""
from __future__ import annotations

import asyncio
import itertools
import logging
import math
import random
from dataclasses import dataclass
from typing import Dict, List, Optional, Sequence, Set, Tuple

from bkitevsim.core import BkSysFuture, Event
from bkitevsim.models import QueueEventType, QueueJob, QueueStationReply

from .config import NODES, ShopBotConfig
from .engine import ShopLP, guarded

logger = logging.getLogger(__name__)


class ShopEvent:
    """Event types exchanged by the application LPs (station events: QueueEventType)."""

    CHAT_MESSAGE = "CHAT_MESSAGE"   # chat session -> bot: a new message was sent
    ANSWER_SHOWN = "ANSWER_SHOWN"   # bot -> chat session: answer or error notice is visible
    CALL_TIMEOUT = "CALL_TIMEOUT"   # bot -> bot: virtual-time timeout of one station call


class Outcome:
    """Final state of a message (design Table 1.5)."""

    PENDING = "pending"
    STORED = "stored"         # S1 done correctly
    ANSWERED = "answered"     # S2/S3 done correctly
    LLM_ERROR = "llm_error"   # S2/S3 cannot do: an LLM call failed
    TIMEOUT = "timeout"       # S2/S3 cannot do: the LLM call timed out (optional safeguard)
    CANCELLED = "cancelled"   # still in flight when the run ended


class StationCallError(Exception):
    """A station call did not produce a usable result."""


class LlmCallError(StationCallError):
    """The LLM call failed (probability f): the user sees an error notice."""


class CallTimeoutError(StationCallError):
    """A station call exceeded its timeout in virtual time."""


@dataclass
class ChatMessage:
    """One chat message and the context it carries through the network."""

    msg_id: int
    chat_id: int
    t_sent: float
    is_question: bool
    llm_calls: int = 0
    reads: int = 0
    outcome: str = Outcome.PENDING
    t_shown: float = math.nan    # answer or error notice visible in the chat
    t_stored: float = math.nan   # written to the database

    @property
    def service(self) -> str:
        """Return the design service: S1 message, S2 or S3 question."""
        if not self.is_question:
            return "S1"
        return "S3" if self.reads else "S2"

    @property
    def response_time(self) -> float:
        """Return the /ask response time: sent until shown (NaN for S1)."""
        return self.t_shown - self.t_sent


class ChatSessionsLP(ShopLP):
    """Customers and staff of N_chat chat sessions: source and sink of messages."""

    def __init__(self, lp_id: int, cfg: ShopBotConfig, bot_lp: int, seed: int,
                 script: Optional[Sequence[Tuple[float, bool]]] = None) -> None:
        """Create the chat side.

        Args:
            lp_id: LP id.
            cfg: Run configuration (N_chat, lambda_chat, q, horizon).
            bot_lp: LP id of the bot.
            seed: Seed of the sessions' random streams.
            script: Optional trace ``[(t_sent, is_question), ...]`` replayed by
                chat 0 instead of the Poisson sessions (verification runs).
        """
        super().__init__(lp_id, "chat-sessions")
        self.cfg = cfg
        self.bot_lp = bot_lp
        self.seed = seed
        self.script = sorted(script) if script is not None else None
        self.messages: List[ChatMessage] = []
        self._ids = itertools.count(1)

    async def coroutine_run(self) -> None:
        """Run all chat sessions concurrently until the end of the window."""
        if self.script is not None:
            await self._replay(self.script)
            return
        logger.info("t=%.3f chats: %d sessions open (lambda=%.2f msg/s)",
                    self.now, self.cfg.n_chat, self.cfg.lam)
        await asyncio.gather(*(self._session(i) for i in range(self.cfg.n_chat)))
        logger.info("t=%.3f chats: sessions closed after %d messages",
                    self.now, len(self.messages))

    async def _replay(self, script: Sequence[Tuple[float, bool]]) -> None:
        """Send the scripted messages at their exact virtual times."""
        for t_sent, is_question in script:
            await self.wait_until(t_sent)
            self._send(0, is_question)

    def _send(self, chat_id: int, is_question: bool) -> None:
        """Create one message and hand it to the bot (non-blocking send)."""
        msg = ChatMessage(msg_id=next(self._ids), chat_id=chat_id, t_sent=self.now,
                          is_question=is_question)
        self.messages.append(msg)
        logger.info("t=%.3f chat %d: sends #%d %s", self.now, chat_id, msg.msg_id,
                    "/ask question" if is_question else "message")
        self.emit(self.bot_lp, ShopEvent.CHAT_MESSAGE, msg)

    async def _session(self, chat_id: int) -> None:
        """Send one chat's messages: a Poisson stream with rate lambda_chat.

        Each gap is awaited in virtual time, which suspends this session only.
        Every session ends at the horizon: the framework keeps one wait status
        per LP, so a session that returned early would mark the LP as ready
        while its siblings still wait, and the clock would stop.
        """
        rng = random.Random(f"{self.seed}:chat:{chat_id}")
        horizon = self.cfg.horizon
        while True:
            gap = rng.expovariate(self.cfg.lambda_chat)
            if self.now + gap >= horizon:
                await self.wait_until(horizon)
                return
            await self.advance_time(gap)
            self._send(chat_id, rng.random() < self.cfg.q)

    @guarded
    def handle_event(self, event: Event) -> None:
        """Receive the answers and error notices shown in the chats."""
        if event.event_type == ShopEvent.ANSWER_SHOWN:
            msg: ChatMessage = event.payload
            msg.t_shown = self.now
            logger.info("t=%.3f chat %d: sees %s for #%d after %.3fs (%d LLM calls, %d reads)",
                        self.now, msg.chat_id,
                        "the answer" if msg.outcome == Outcome.ANSWERED else "an error notice",
                        msg.msg_id, msg.response_time, msg.llm_calls, msg.reads)
        else:
            super().handle_event(event)


class ShopBotLP(ShopLP):
    """The asynchronous platform that moves every message through the five stations."""

    def __init__(self, lp_id: int, cfg: ShopBotConfig, stations: Dict[str, int],
                 chats_lp: int, seed: int) -> None:
        """Create the bot.

        Args:
            lp_id: LP id of the bot.
            cfg: Run configuration.
            stations: Station LP id per node name (see ``config.NODES``).
            chats_lp: LP id of :class:`ChatSessionsLP`.
            seed: Seed of the routing decisions (does the LLM need data?).
        """
        super().__init__(lp_id, "shop-bot")
        self.cfg = cfg
        self.stations = stations
        self.chats_lp = chats_lp
        self.rng = random.Random(f"{seed}:bot")
        self.outstanding: Dict[str, int] = {node: 0 for node in NODES}
        self.samples: List[Tuple[float, int, int]] = []  # (t, questions in flight, jobs at LLM)
        self.lifecycle: Dict[str, int] = {
            "tasks_created": 0, "tasks_done": 0, "tasks_cancelled": 0, "tasks_failed": 0,
            "llm_errors": 0, "timeouts": 0, "jobs_withdrawn": 0, "late_results": 0,
        }
        self._calls: Dict[int, Tuple[str, BkSysFuture]] = {}  # job id -> (node, future)
        self._withdrawn: Set[int] = set()
        self._tasks: Set[asyncio.Task] = set()
        self._group: Optional[asyncio.TaskGroup] = None

    # ------------------------------------------------------------- supervisor
    async def coroutine_run(self) -> None:
        """Supervise the question tasks and sample the state until ``end_time``.

        The tasks live in a ``TaskGroup``: when the run ends, questions still in
        flight are cancelled, and the group waits until every task has finished.
        """
        end = self.cfg.end_time
        try:
            async with asyncio.TaskGroup() as group:
                self._group = group
                logger.info("t=%.3f bot: online", self.now)
                while self.now < end:
                    await self.wait_until(min(self.now + self.cfg.sample_dt, end))
                    self.samples.append((self.now, len(self._tasks), self.outstanding["llm"]))
                for task in list(self._tasks):
                    task.cancel()
        except Exception as exc:
            self.errors.append(exc)
            raise
        finally:
            self._group = None

    # ----------------------------------------------------------------- events
    @guarded
    def handle_event(self, event: Event) -> None:
        """Route new messages, station results and timeouts; never wait here."""
        etype = event.event_type
        if etype == ShopEvent.CHAT_MESSAGE:
            self._submit("classifier", event.payload)
        elif etype == QueueEventType.JOB_DONE:
            self._on_job_done(event.payload)
        elif etype == ShopEvent.CALL_TIMEOUT:
            self._on_call_timeout(event.payload)
        else:
            super().handle_event(event)

    def _submit(self, node: str, msg: ChatMessage) -> QueueJob:
        """Hand ``msg`` to station ``node`` and return at once (non-blocking send)."""
        job = QueueJob(kind=node, msg=msg, reply_to=self.lp_id)
        self.outstanding[node] += 1
        self.emit(self.stations[node], QueueEventType.JOB_ARRIVAL, job)
        return job

    def _on_job_done(self, reply: QueueStationReply) -> None:
        """Resolve the future of an awaited call, or route a fire-and-forget job."""
        job = reply.job
        if job.job_id in self._withdrawn:  # finished before the withdrawal arrived
            self._withdrawn.discard(job.job_id)
            self.lifecycle["late_results"] += 1
            return
        self.outstanding[job.kind] -= 1
        pending = self._calls.pop(job.job_id, None)
        if pending is not None:  # a question task awaits this job
            _, future = pending
            if future.done():  # timed out or cancelled at this same instant
                self.lifecycle["late_results"] += 1
            elif reply.ok:
                future.set_result(reply)
            else:
                future.set_exception(LlmCallError(f"LLM call failed for #{job.msg.msg_id}"))
            return
        msg: ChatMessage = job.msg
        if job.kind == "classifier":
            if msg.is_question:
                self._spawn(msg)
            else:
                self._submit("write", msg)  # S1: store it, do not wait
        elif job.kind == "write":
            msg.t_stored = self.now
            if not msg.is_question:
                msg.outcome = Outcome.STORED
            logger.info("t=%.3f bot: #%d stored", self.now, msg.msg_id)
        else:
            raise RuntimeError(f"unexpected JOB_DONE from {job.kind} for #{msg.msg_id}")

    def _on_call_timeout(self, job_id: int) -> None:
        """Fail the awaited call if it is still running (stale timers are ignored)."""
        pending = self._calls.get(job_id)
        if pending is not None and not pending[1].done():
            pending[1].set_exception(CallTimeoutError(f"{pending[0]} call {job_id} timed out"))

    # ------------------------------------------------------------ async calls
    async def _call(self, node: str, msg: ChatMessage,
                    timeout: Optional[float] = None) -> QueueStationReply:
        """Send ``msg`` to station ``node`` and await its completion future.

        The bot keeps serving other events while this task is suspended. If the
        call times out (virtual time) or the task is cancelled, the job is
        withdrawn from the station with ``JOB_CANCEL`` to free its server.
        """
        job = self._submit(node, msg)
        future = self._event_loop.create_future()
        self._calls[job.job_id] = (node, future)
        if timeout is not None:
            self.emit(self.lp_id, ShopEvent.CALL_TIMEOUT, job.job_id, delay=timeout)
        try:
            return await future
        except (asyncio.CancelledError, CallTimeoutError):
            if self._calls.pop(job.job_id, None) is not None:
                self._withdrawn.add(job.job_id)
                self.outstanding[node] -= 1
                self.lifecycle["jobs_withdrawn"] += 1
                self.emit(self.stations[node], QueueEventType.JOB_CANCEL, job.job_id)
            raise

    def _spawn(self, msg: ChatMessage) -> None:
        """Create the question's task in the supervisor's TaskGroup."""
        if self._group is None:
            raise RuntimeError("question arrived while the bot is not running")
        task = self._group.create_task(self._answer(msg), name=f"ask-{msg.msg_id}")
        self._tasks.add(task)
        task.add_done_callback(self._on_task_done)
        self.lifecycle["tasks_created"] += 1
        logger.info("t=%.3f bot: #%d is a /ask question -> task created", self.now, msg.msg_id)

    async def _answer(self, msg: ChatMessage) -> None:
        """Answer one /ask question (services S2 and S3 of design Table 1.4).

        Each LLM call ends in an error (probability f), a request for data
        (probability (1-f)p) or an answer. A request frees the LLM server; the
        question reads the database and joins the LLM queue again with the data.
        """
        try:
            try:
                while True:
                    await self._call("llm", msg, timeout=self.cfg.llm_timeout)
                    msg.llm_calls += 1
                    if self.rng.random() >= self.cfg.p:
                        msg.outcome = Outcome.ANSWERED
                        break
                    logger.info("t=%.3f bot: #%d LLM needs data -> Read Database",
                                self.now, msg.msg_id)
                    await self._call("read", msg)
                    msg.reads += 1
            except LlmCallError:
                msg.llm_calls += 1
                msg.outcome = Outcome.LLM_ERROR
                self.lifecycle["llm_errors"] += 1
                logger.info("t=%.3f bot: #%d LLM call failed -> error notice", self.now, msg.msg_id)
            except CallTimeoutError:
                msg.llm_calls += 1
                msg.outcome = Outcome.TIMEOUT
                self.lifecycle["timeouts"] += 1
                logger.info("t=%.3f bot: #%d LLM call timed out -> error notice",
                            self.now, msg.msg_id)
            await self._call("reply", msg)
            self.emit(self.chats_lp, ShopEvent.ANSWER_SHOWN, msg)
            self._submit("write", msg)  # store the result, do not wait
        except asyncio.CancelledError:
            msg.outcome = Outcome.CANCELLED
            raise

    def _on_task_done(self, task: asyncio.Task) -> None:
        """Account for a finished question task (done, cancelled or failed)."""
        self._tasks.discard(task)
        if task.cancelled():
            self.lifecycle["tasks_cancelled"] += 1
        elif task.exception() is not None:
            self.lifecycle["tasks_failed"] += 1  # the TaskGroup aborts the run
        else:
            self.lifecycle["tasks_done"] += 1

    @property
    def in_flight(self) -> int:
        """Return the number of question tasks not finished yet."""
        return len(self._tasks)
