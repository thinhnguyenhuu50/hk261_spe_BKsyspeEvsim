"""Event loop and logical-process base class for the shop chatbot simulator.

``ShopEventLoop`` extends ``bkitevsim.core.BkSysCoEventLoop`` without editing
the framework. It corrects three framework behaviours that would otherwise
bias the results:

* ``LadderQueue`` stores an event in bucket ``int(t / width) % 1024``. Past
  ``1024 * width`` the index wraps and events leave the queue out of
  timestamp order. The bucket width is therefore derived from ``end_time``,
  and :meth:`ShopLP.emit` never queues an event stamped after ``end_time``.
* ``_run_async`` yields to asyncio only three times before it moves the
  clock. A task woken by a future that needs more rounds would then act at a
  later virtual time. Here the clock moves only when no coroutine can run.
* ``wait_for(timeout=...)`` counts wall-clock seconds. Timeouts in this
  simulator are self-sent events instead, so they elapse in virtual time.

Every delivered event also passes through a causality check.
"""
from __future__ import annotations

import asyncio
import functools
import logging
import math
from typing import Any, Callable, Dict, List, Optional

from bkitevsim.core import BkSysCoEventLoop, BkSysCoLogicalProcess, Event

logger = logging.getLogger(__name__)

LADDER_BUCKETS = 1024          # fixed by bkitevsim.queues.LadderQueue
_BUCKET_MARGIN = 24            # keeps t <= end_time well inside one ladder cycle
_MAX_SETTLE_ROUNDS = 10_000    # guard against a coroutine that never suspends


def quiet_framework_logs() -> None:
    """Silence bkitevsim's per-run INFO/WARNING lines (used before batch runs)."""
    logging.getLogger("bkitevsim").setLevel(logging.ERROR)


class TraceChecker:
    """Observe every delivered event: causality check, counts and a short trace."""

    def __init__(self, keep: int = 0) -> None:
        """Create the checker; ``keep`` first events are stored for printing."""
        self.keep = keep
        self.trace: List[Event] = []
        self.events = 0
        self.violations = 0
        self.last_timestamp = 0.0
        self.by_type: Dict[str, int] = {}

    def observe(self, event: Event) -> None:
        """Record one delivered event; an older timestamp is a causality violation."""
        self.events += 1
        if event.timestamp < self.last_timestamp - 1e-9:
            self.violations += 1
            logger.error("causality violation: %r delivered after t=%.6f",
                         event, self.last_timestamp)
        self.last_timestamp = max(self.last_timestamp, event.timestamp)
        self.by_type[event.event_type] = self.by_type.get(event.event_type, 0) + 1
        if len(self.trace) < self.keep:
            self.trace.append(event)


class ShopEventLoop(BkSysCoEventLoop):
    """``BkSysCoEventLoop`` that settles all coroutines before it advances virtual time."""

    def __init__(self, end_time: float, trace_keep: int = 0,
                 loop_factory: Optional[Callable[[], asyncio.AbstractEventLoop]] = None) -> None:
        """Create the loop.

        Args:
            end_time: Virtual time at which the simulation stops.
            trace_keep: Number of delivered events kept for a printed trace.
            loop_factory: asyncio loop factory for :class:`asyncio.Runner`;
                ``None`` uses the platform default.
        """
        if not math.isfinite(end_time) or end_time <= 0:
            raise ValueError("end_time must be a positive finite number")
        width = max(end_time / (LADDER_BUCKETS - _BUCKET_MARGIN), 1e-6)
        super().__init__(end_time=end_time, bucket_width=width)
        self.bucket_width = width
        self.trace = TraceChecker(keep=trace_keep)
        self._on_event = self.trace.observe
        self._loop_factory = loop_factory
        self._settle_rounds = 0
        self.stats["settle_rounds"] = 0
        self.stats["dropped_after_end"] = 0

    def run(self, max_iterations: Optional[int] = None) -> Dict[str, Any]:
        """Run the virtual-time loop inside an ``asyncio.Runner`` (custom event loop).

        Args:
            max_iterations: Optional cap on clock advances (debugging).

        Returns:
            Framework statistics: events processed, wall time, ...
        """
        with asyncio.Runner(loop_factory=self._loop_factory) as runner:
            return runner.run(self._run_async(max_iterations))

    def _process_events_at_current_time(self) -> int:
        """Deliver due events; report progress while asyncio still has ready work.

        A positive return value makes the base ``_run_async`` yield to asyncio
        again instead of advancing the clock, so tasks woken by a future finish
        their step (and send their events) at the current virtual time.

        Returns:
            Number of delivered events, or 1 while coroutines are still runnable.
        """
        processed = super()._process_events_at_current_time()
        if processed:
            self._settle_rounds = 0
            return processed
        if self._asyncio_has_ready_work():
            if self._settle_rounds < _MAX_SETTLE_ROUNDS:
                self._settle_rounds += 1
                self.stats["settle_rounds"] += 1
                return 1
            logger.warning("coroutines still runnable after %d rounds at t=%.6f",
                           self._settle_rounds, self.current_time)
        self._settle_rounds = 0
        return 0

    @staticmethod
    def _asyncio_has_ready_work() -> bool:
        """Return True when the running asyncio loop has callbacks waiting to run."""
        loop = asyncio.get_running_loop()
        return bool(getattr(loop, "_ready", None))  # CPython BaseEventLoop internals


def guarded(handler: Callable[[Any, Event], None]) -> Callable[[Any, Event], None]:
    """Decorate ``handle_event`` so an exception is remembered, not only logged.

    ``BkSysCoEventLoop`` logs and swallows exceptions raised by ``handle_event``.
    The decorated LP stores them in ``self.errors`` and the run fails loudly.
    """
    @functools.wraps(handler)
    def wrapper(self: "ShopLP", event: Event) -> None:
        try:
            handler(self, event)
        except Exception as exc:  # re-raised: the framework logs it as well
            self.errors.append(exc)
            raise
    return wrapper


class ShopLP(BkSysCoLogicalProcess):
    """Coroutine LP with virtual-time helpers shared by all shop chatbot LPs."""

    def __init__(self, lp_id: int, name: str) -> None:
        """Create the LP; events between in-process LPs use zero lookahead."""
        super().__init__(lp_id, lookahead=0.0)
        self.name = name
        self.errors: List[BaseException] = []

    @property
    def now(self) -> float:
        """Return the current virtual time of the event loop."""
        return self._event_loop.current_time if self._event_loop else 0.0

    def emit(self, receiver: int, event_type: str, payload: Any = None,
             delay: float = 0.0) -> Event:
        """Send ``event_type`` to ``receiver`` at ``now + delay`` without blocking.

        Events stamped after ``end_time`` would never be delivered; they are
        counted and dropped so they cannot wrap the LadderQueue.

        Args:
            receiver: Destination LP id.
            event_type: Event type name.
            payload: Event payload.
            delay: Virtual-time delay, >= 0.

        Returns:
            The created event.
        """
        if delay < 0 or math.isnan(delay):
            raise ValueError(f"invalid delay {delay}")
        if self._event_loop is None:
            raise RuntimeError("Event loop not set")
        event = Event(timestamp=self.now + delay, sender_id=self.lp_id,
                      receiver_id=receiver, event_type=event_type, payload=payload)
        if event.timestamp > self._event_loop.end_time:
            stats = self._event_loop.stats
            stats["dropped_after_end"] = stats.get("dropped_after_end", 0) + 1
            return event
        self.send_event(event)
        return event

    async def coroutine_run(self) -> None:
        """Passive LPs do all their work in ``handle_event``."""
        return None
