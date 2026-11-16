"""Thin layer over bkitevsim: a safer event loop and a base LP with ``emit``.

Two framework behaviours are corrected here without editing ``bkitevsim``:

* ``BkSysCoEventLoop`` yields to asyncio only three times before it advances
  virtual time. A coroutine that needs more rounds (for example a task that
  resumes through ``asyncio.gather``) could then send an event stamped in the
  past. :class:`SimEventLoop` keeps virtual time frozen until no coroutine is
  runnable any more.
* ``LadderQueue`` maps a timestamp to bucket ``int(t / width) % 1024``. Past
  ``1024 * width`` the index wraps and events leave out of order, so the
  bucket width is derived from ``end_time`` and :meth:`SimLP.emit` never
  queues an event stamped after ``end_time`` (it would never run anyway).
"""
from __future__ import annotations

import asyncio
import logging
import math
from typing import Any, Dict, Optional

from bkitevsim.core import BkSysCoEventLoop, BkSysCoLogicalProcess, Event

logger = logging.getLogger(__name__)

LADDER_BUCKETS = 1024
_MAX_SETTLE_SPINS = 10_000


def quiet_framework_logs() -> None:
    """Silence bkitevsim's end-of-run warning (also used as a worker initializer)."""
    logging.getLogger("bkitevsim").setLevel(logging.ERROR)


class TraceChecker:
    """Observe every delivered event and count causality violations."""

    def __init__(self) -> None:
        """Start with an empty trace."""
        self.events = 0
        self.last_timestamp = 0.0
        self.violations = 0
        self.by_type: Dict[str, int] = {}

    def observe(self, event: Event) -> None:
        """Record one event; a timestamp lower than the previous one is a violation."""
        self.events += 1
        if event.timestamp < self.last_timestamp - 1e-12:
            self.violations += 1
            logger.error("causality violation: %s after t=%.6f", event, self.last_timestamp)
        self.last_timestamp = max(self.last_timestamp, event.timestamp)
        self.by_type[event.event_type] = self.by_type.get(event.event_type, 0) + 1


class SimEventLoop(BkSysCoEventLoop):
    """BkSysCoEventLoop that never advances virtual time while coroutines can still run."""

    def __init__(self, end_time: float) -> None:
        """Create the loop; the ladder bucket width is chosen so indexes never wrap."""
        width = max(end_time / (LADDER_BUCKETS - 24), 1e-3)
        super().__init__(end_time=end_time, bucket_width=width)
        self.bucket_width = width
        self.trace = TraceChecker()
        self._on_event = self.trace.observe
        self.stats["settle_spins"] = 0
        self._spins = 0

    def _process_events_at_current_time(self) -> int:
        """Deliver due events; report pseudo-progress while asyncio still has ready work.

        Returning a positive count makes the base ``_run_async`` yield to asyncio
        again instead of moving the clock, so sub-tasks woken by a future finish
        their step (and send their events) at the current virtual time.
        """
        processed = super()._process_events_at_current_time()
        if processed:
            self._spins = 0
            return processed
        if self._asyncio_has_ready_work() and self._spins < _MAX_SETTLE_SPINS:
            self._spins += 1
            self.stats["settle_spins"] += 1
            return 1
        if self._spins >= _MAX_SETTLE_SPINS:
            logger.warning("coroutines still runnable after %d spins at t=%.6f",
                           self._spins, self.current_time)
        self._spins = 0
        return 0

    @staticmethod
    def _asyncio_has_ready_work() -> bool:
        """Return True when the running asyncio loop has callbacks waiting to run."""
        loop = asyncio.get_running_loop()
        ready = getattr(loop, "_ready", None)  # CPython BaseEventLoop internals
        return bool(ready)


class SimLP(BkSysCoLogicalProcess):
    """Coroutine LP with a small helper to send timestamped events."""

    def __init__(self, lp_id: int, name: str) -> None:
        """Create the LP; in-process messages use zero lookahead."""
        super().__init__(lp_id, lookahead=0.0)
        self.name = name

    @property
    def now(self) -> float:
        """Return the current virtual time of the event loop."""
        return self._event_loop.current_time if self._event_loop else 0.0

    def emit(self, receiver: int, event_type: str, payload: Any = None,
             delay: float = 0.0) -> Event:
        """Send ``event_type`` to ``receiver`` at ``now + delay`` (non-blocking)."""
        if delay < 0 or math.isnan(delay):
            raise ValueError(f"invalid delay {delay}")
        event = Event(timestamp=self.now + delay, sender_id=self.lp_id,
                      receiver_id=receiver, event_type=event_type, payload=payload)
        loop = self._event_loop
        if loop is not None and event.timestamp > loop.end_time:
            # Never delivered anyway; keeping it out of the ladder avoids bucket wrap.
            loop.stats["dropped_after_end"] = loop.stats.get("dropped_after_end", 0) + 1
            return event
        self.send_event(event)
        return event

    async def coroutine_run(self) -> None:
        """Passive LPs do all their work in ``handle_event``; nothing to run."""
        return None

    def summary(self) -> Optional[Dict[str, Any]]:
        """Return end-of-run statistics (override in subclasses)."""
        return None
