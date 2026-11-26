# Copyright (C) 2026 pdnguyen of HCMC University of Technology VNU-HCM
#
# BkitTEvSim release
# Source Code License Grant: The authors hereby grant to Licensee
# personal permission to use and modify the Licensed Source Code
# for the sole purpose of studying while attending the course CO3007.
#
# Coroutine Logical Process module for BkitTEvSim Simulation Framework
#
"""
BkSys Co-Simulation Logical Process and Event Loop for PDES.

This module provides the BkSysCoLogicalProcess base class and BkSysCoEventLoop
for coroutine-based simulation using cooperative multitasking.
"""
from __future__ import annotations
import time
import logging
import asyncio
from dataclasses import dataclass, field
from enum import Enum
from collections import defaultdict
import typing as tp

from .event import Event
from .logical_process import BkSysLogicalProcess, BkSysLogicalProcessState
from bkitevsim.queues import PriorityQueue

logger = logging.getLogger(__name__)

T = tp.TypeVar('T')


class BkSysFuture(asyncio.Future):
    """BkSys-specific future implementation using asyncio.Future."""
    pass

# Constants for wait return conditions
FIRST_COMPLETED = asyncio.FIRST_COMPLETED
FIRST_EXCEPTION = asyncio.FIRST_EXCEPTION
ALL_COMPLETED = asyncio.ALL_COMPLETED

# Error types (re-exported from asyncio)
CANCELLED_ERROR = asyncio.CancelledError
TIMEOUT_ERROR = asyncio.TimeoutError


class BkSysCoLPStatus(Enum):
    """Status of a coroutine-based LP.
    
    Attributes:
        READY: LP is ready to run.
        WAITING_EVENT: LP is waiting for an event.
        WAITING_TIME: LP is waiting for virtual time to advance.
        SUSPENDED: LP is suspended.
        TERMINATED: LP has terminated.
    """
    READY = "ready"
    WAITING_EVENT = "waiting_event"
    WAITING_TIME = "waiting_time"
    SUSPENDED = "suspended"
    TERMINATED = "terminated"


class BkSysCoEventLoop:
    """
    Single-threaded coroutine-based event loop for PDES.

    This event loop runs LogicalProcess coroutines cooperatively.
    Each LP is a coroutine that yields control via await statements.
    The loop manages a priority queue of events and runs ready coroutines.
    Uses LadderQueue internally for parallel-capable priority queue operations.

    Virtual time only advances when no coroutine can run any more, so a task
    woken at time t always acts (and stamps its events) at time t. All waits,
    including timeouts, are measured in virtual time, never in wall-clock time.

    Attributes:
        end_time: Simulation end time.
        current_time: Current simulation time.
        stats: Dictionary containing simulation statistics.
    """

    # Upper bound on asyncio rounds spent at one virtual instant without any
    # event being delivered (guards against a coroutine that never suspends).
    MAX_SETTLE_ROUNDS = 10_000

    def __init__(self, end_time: float = float('inf'), bucket_width: float = 1.0):
        """Initialize the BkSysCoEventLoop.
        
        Args:
            end_time: Simulation end time. Defaults to infinity.
            bucket_width: Bucket width for priority queue. Defaults to 1.0.
        """
        self.end_time = end_time
        self._current_time = 0.0
        self._running = False
        
        # Event queue using PDES LadderQueue
        self._event_queue = PriorityQueue[Event](bucket_width=bucket_width)
        self._sequence = 0
        
        # LP coroutines and their state
        self._lp_coroutines: tp.Dict[int, tp.Any] = {}  # Can be callable or Task
        self._lp_instances: tp.Dict[int, BkSysLogicalProcess] = {}  # Store LP instances for handle_event
        self._lp_status: tp.Dict[int, BkSysCoLPStatus] = {}
        self._lp_waiting_for: tp.Dict[int, tp.Any] = {}
        
        # Event waiters: event_type -> list of (lp_id, future)
        self._event_waiters: tp.Dict[str, tp.List[tuple]] = defaultdict(list)
        
        # Time waiters: priority queue of (target_time, lp_id, future)
        self._time_waiters = PriorityQueue[tuple](bucket_width=bucket_width)
        
        # Statistics
        self.stats = {
            "events_processed": 0,
            "coroutines_scheduled": 0,
            "context_switches": 0,
            "settle_rounds": 0,
            "wall_time": 0.0
        }
        self._settle_rounds = 0
        
        # Callbacks
        self._on_event: tp.Optional[tp.Callable[[Event], None]] = None
        self._on_lp_complete: tp.Optional[tp.Callable[[int], None]] = None
    
    @property
    def current_time(self) -> float:
        """Get current simulation time.
        
        Returns:
            Current simulation time.
        """
        return self._current_time
    
    def register_lp(self, lp: BkSysLogicalProcess) -> None:
        """Register a LogicalProcess coroutine.
        
        Args:
            lp: The LogicalProcess to register.
            
        Raises:
            ValueError: If registered LP is duplicate.
        """
        if lp.lp_id in self._lp_coroutines:
            raise ValueError(f"LP {lp.lp_id} already registered")
        
        # Store the LP instance for handle_event delivery
        self._lp_instances[lp.lp_id] = lp
        
        # Store the coroutine factory (not the task yet - no running loop)
        self._lp_coroutines[lp.lp_id] = lp.coroutine_run
        self._lp_status[lp.lp_id] = BkSysCoLPStatus.READY
        
        logger.debug(f"Registered coroutine LP {lp.lp_id}")
    
    def _create_lp_tasks(self) -> None:
        """Create tasks for all registered LPs (call when loop is running).
        
        Args: None
        """
        for lp_id, coro_factory in list(self._lp_coroutines.items()):
            if callable(coro_factory):
                coro = coro_factory()
                task = asyncio.create_task(coro)
                self._lp_coroutines[lp_id] = task
    
    def schedule_event(self, event: Event) -> None:
        """Schedule an event for delivery at its timestamp.
        
        Args:
            event: The event to schedule.
        """
        self._event_queue.push(event)
        # Waiters are notified in _process_events_at_current_time when the event's timestamp is reached
    
    def schedule_event_at(self, timestamp: float, event: Event) -> None:
        """Schedule an event at a specific timestamp (for LP use).
        
        Args:
            timestamp: The timestamp for the event.
            event: The event to schedule.
        """
        event.timestamp = timestamp
        self.schedule_event(event)
    
    def create_future(self):
        """Create a new PDES future.
        
        Returns:
            A new BkSysFuture instance.
        """
        return BkSysFuture()
    
    async def wait_for_event(self, lp_id: int, event_type: str, timeout: float = None) -> Event:
        """Coroutine wait for a specific event type.
        Elaspse time control until an event of the given type arrives.

        Args:
            lp_id: ID of the LP waiting for the event.
            event_type: Type of event to wait for.
            timeout: Optional timeout in virtual (simulation) seconds. An event
                stamped exactly at the deadline arrives too late.

        Returns:
            The received event.

        Raises:
            TIMEOUT_ERROR: If the virtual-time timeout expires before the event arrives.
        """
        future = self.create_future()
        self._event_waiters[event_type].append((lp_id, future))
        self._lp_status[lp_id] = BkSysCoLPStatus.WAITING_EVENT
        self._lp_waiting_for[lp_id] = event_type
        timer = self._start_timer(lp_id, timeout)

        try:
            if timer is None:
                return await future
            await asyncio.wait([future, timer], return_when=FIRST_COMPLETED)
            if future.done() and not future.cancelled():
                return future.result()
            raise TIMEOUT_ERROR(
                f"no '{event_type}' event within {timeout} virtual seconds (t={self._current_time})")
        finally:
            if timer is not None:
                timer.cancel()
            if not future.done():
                future.cancel()
            self._remove_waiter(event_type, future)
            self._lp_status[lp_id] = BkSysCoLPStatus.READY

    def _start_timer(self, lp_id: int, timeout: tp.Optional[float]) -> tp.Optional[BkSysFuture]:
        """Return a future the scheduler resolves after ``timeout`` virtual seconds.

        Args:
            lp_id: ID of the LP that owns the timer.
            timeout: Delay in virtual seconds, or None for no timer.

        Returns:
            The timer future, or None when ``timeout`` is None.

        Raises:
            ValueError: If ``timeout`` is negative or NaN.
        """
        if timeout is None:
            return None
        if not timeout >= 0:
            raise ValueError(f"timeout must be >= 0, got {timeout}")
        deadline = self._current_time + timeout
        timer = self.create_future()
        self._time_waiters.push((deadline, lp_id, timer), priority=deadline)
        return timer

    def _remove_waiter(self, event_type: str, future: BkSysFuture) -> None:
        """Remove one event waiter (other waiters of the same LP stay registered).

        Args:
            event_type: Event type the future waits for.
            future: The waiter's future.
        """
        waiters = self._event_waiters.get(event_type)
        if waiters:
            self._event_waiters[event_type] = [(lid, f) for lid, f in waiters if f is not future]
    
    async def wait_until_time(self, lp_id: int, target_time: float) -> float:
        """Coroutine wait until virtual time reaches target_time.
        Elaspse time control until the simulation time advances.
        
        Args:
            lp_id: ID of the LP waiting for time.
            target_time: Target virtual time to wait for.
            
        Returns:
            Current virtual time (>= target_time).
        """
        if target_time <= self._current_time:
            return self._current_time
        
        future = self.create_future()
        self._time_waiters.push((target_time, lp_id, future), priority=target_time)
        self._lp_status[lp_id] = BkSysCoLPStatus.WAITING_TIME
        self._lp_waiting_for[lp_id] = target_time
        
        try:
            await future
            return self._current_time
        finally:
            self._lp_status[lp_id] = BkSysCoLPStatus.READY
    
    async def advance_time(self, lp_id: int, delta: float) -> float:
        """Advance virtual time by delta and yield control.
        
        Args:
            lp_id: ID of the LP advancing time.
            delta: Time delta to advance.
            
        Returns:
            Elapsed new virtual time.
        """
        target = self._current_time + delta
        return await self.wait_until_time(lp_id, target)
    
    def _advance_time_to_next_event(self) -> bool:
        """Advance simulation time to the next event or time waiter.
        
        Returns:
            True if time advanced, False otherwise.
        """
        # Get next event time peek priority from event queue
        next_event_time = self._event_queue.peek_priority()
        
        # Fallback: if peek_priority returns None
        #           but queue has items, scan buckets directly
        if next_event_time is None and (self._event_queue.size() > 0 
           or hasattr(self._event_queue._queue, '_buckets')):
            # Scan all buckets to find minimum timestamp
            min_ts = None
            for bucket in self._event_queue._queue._buckets.values():
                if bucket:
                    ts = bucket[0][0]
                    if min_ts is None or ts < min_ts:
                        min_ts = ts
            if min_ts is not None and min_ts <= self.end_time:
                next_event_time = min_ts

        # Verify next_event_time existance and is within end_time
        if next_event_time is None and hasattr(self._event_queue, '_heap') and self._event_queue._heap:
            next_event_time = self._event_queue._heap[0][0]
        
        # Drop waiters nobody awaits any more (e.g. a timeout timer cancelled
        # because its event arrived first) so they cannot pull the clock forward.
        next_waiter_time = None
        while not self._time_waiters.is_empty():
            next_waiter = self._time_waiters.peek()
            if next_waiter is not None and next_waiter[2].done():
                self._time_waiters.pop()
                continue
            if next_waiter:
                next_waiter_time = next_waiter[0]
            break
        
        # Get next_time as the minimum valid time
        next_time = None
        if next_event_time is not None and next_event_time <= self.end_time:
            next_time = next_event_time
        if next_waiter_time is not None and next_waiter_time <= self.end_time:
            if next_time is None or next_waiter_time < next_time:
                next_time = next_waiter_time
        
        if next_time is None:
            return False
        
        # Resolve time waiters
        while not self._time_waiters.is_empty():
            waiter = self._time_waiters.peek()
            if waiter is None:
                break
            wait_time = waiter[0]
            if wait_time > next_time:
                break
            _, lp_id, future = self._time_waiters.pop()
            self._current_time = wait_time
            if not future.done():
                future.set_result(wait_time)
                self._lp_status[lp_id] = BkSysCoLPStatus.READY
        
        self._current_time = next_time
        return True
    
    def _process_events_at_current_time(self) -> int:
        """Process all events at current time.
        
        Returns:
            Number of events processed.
        """
        # check existed events at current time (non-empty event queue)            
        count = 0
        while not self._event_queue.is_empty():
            next_priority = self._event_queue.peek_priority()
            if next_priority is None or next_priority > self._current_time:
                break
            event = self._event_queue.pop()
            if event is None:
                break
            if self._on_event:
                self._on_event(event)
            
            # Deliver event to targeted Logical Process holding handle_event
            lp_instance = self._lp_instances.get(event.receiver_id)
            if lp_instance and hasattr(lp_instance, 'handle_event'):
                try:
                    # Sync LP's local virtual time to event timestamp (like SequentialEventDispatcher does)
                    old_lvt = lp_instance.local_virt_time
                    lp_instance.set_local_virt_time(event.timestamp)
                    
                    # Log synchronization for visualization
                    logger.debug(f"SYNC: LP {event.receiver_id} LVT {old_lvt:.3f} -> {event.timestamp:.3f} (GVT={self._current_time:.3f})")
                    
                    lp_instance.handle_event(event)
                except Exception as e:
                    logger.error(f"Error in handle_event for LP {event.receiver_id}: {e}")
            
            # After delivering, check if any LPs are waiting for this event type
            waiters = self._event_waiters.get(event.event_type, [])
            consumed = False
            for lp_id, future in waiters:
                if lp_id == event.receiver_id and not future.done():
                    future.set_result(event)
                    self._lp_status[lp_id] = BkSysCoLPStatus.READY
                    consumed = True

            # Remove fulfilled waiters
            if waiters:
                self._event_waiters[event.event_type] = [
                    (lid, f) for lid, f in waiters
                    if lid != event.receiver_id or not f.done()
                ]

            # A waiter received the event, so the copy that the default
            # handle_event buffered must not be returned a second time.
            if consumed and lp_instance is not None:
                pending = getattr(lp_instance, "_pending_events", None)
                if pending:
                    for i, buffered in enumerate(pending):
                        if buffered is event:
                            del pending[i]
                            break
            
            count += 1
            self.stats["events_processed"] += 1
        
        return count
    
    def run(self, max_iterations: int = None) -> tp.Dict:
        """Run the coroutine event loop.
        
        Args:
            max_iterations: Optional maximum number of iterations.
            
        Returns:
            Dictionary with simulation statistics.
        """
        return asyncio.run(self._run_async(max_iterations))
    
    async def _run_async(self, max_iterations: int = None) -> tp.Dict:
        """Async implementation of the event loop.
        
        Args:
            max_iterations: Optional maximum number of iterations.
            
        Returns:
            Dictionary with simulation statistics.
        """
        # Create tasks for all registered LPs
        self._create_lp_tasks()
        
        self._running = True
        start_wall = time.perf_counter()
        iteration = 0
        
        logger.info(f"Starting coroutine event loop (end_time={self.end_time})")
        
        try:
            # Let coroutines run once to initialize events
            await asyncio.sleep(0)
            
            while self._running:
                if max_iterations and iteration >= max_iterations:
                    logger.info(f"Reached max iterations ({max_iterations})")
                    break
                
                # Check for tasks and status
                for lp_id, task in list(self._lp_coroutines.items()):
                    if isinstance(task, asyncio.Task) and task.done():
                        if self._lp_status.get(lp_id) != BkSysCoLPStatus.TERMINATED:
                            logger.debug(f"LP {lp_id} task completed")
                            self._lp_status[lp_id] = BkSysCoLPStatus.TERMINATED
                            try:
                                task.result()
                            except Exception as e:
                                logger.error(f"LP {lp_id} task failed: {e}")
                
                # Process all events at current time
                processed = self._process_events_at_current_time()
                if processed > 0:
                    logger.debug(f"Processed {processed} events at time {self._current_time}")

                # After processing events, elapse new events to progress time
                if processed > 0:
                    # Elapse a few iterations to allow coroutines to run
                    self._settle_rounds = 0
                    for _ in range(3):
                        await asyncio.sleep(0)
                    continue

                # Coroutines woken at this instant (by an event, a timer or a
                # future) must finish their step before virtual time moves on,
                # however many asyncio rounds that takes. Runnability is read
                # from asyncio itself: the per-LP status flags cannot tell when
                # one of several tasks of the same LP is still waiting.
                if self._coroutines_runnable():
                    for _ in range(3):
                        await asyncio.sleep(0)
                    continue

                # No events and no ready coroutines, process time advancement
                time_advanced = self._advance_time_to_next_event()
                if not time_advanced:
                    alive_lps = [lp_id for lp_id, status in self._lp_status.items()
                             if status != BkSysCoLPStatus.TERMINATED]
                    if not alive_lps:
                        logger.info("All LPs terminated - simulation complete")
                    elif not self._event_queue.is_empty() or not self._time_waiters.is_empty():
                        logger.info(f"Reached end_time={self.end_time}; stopping")
                    else:
                        logger.warning(
                            "No events or timers left before end_time; "
                            f"stranded LPs: "
                            f"{ {lp_id: self._lp_waiting_for.get(lp_id) for lp_id in alive_lps} }")
                    break

                # After processing time advancement, elapse new events to progress time
                for _ in range(3):
                    await asyncio.sleep(0)
                logger.debug(f"Advanced time to {self._current_time}")

                # Update next iteration                
                iteration += 1

        except Exception as e:
            logger.error(f"Event loop error: {e}")
            raise
        finally:
            self._running = False
            pending = [t for t in self._lp_coroutines.values()
                       if isinstance(t, asyncio.Task) and not t.done()]
            for t in pending:
                t.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            self.stats["wall_time"] = time.perf_counter() - start_wall
            logger.info(f"Coroutine event loop finished. "
                       f"Events: {self.stats['events_processed']}, "
                       f"Switches: {self.stats['context_switches']}, "
                       f"Wall time: {self.stats['wall_time']:.4f}s")
        
        return self.get_stats()
    
    def _coroutines_runnable(self) -> bool:
        """Return True while some coroutine can still run at the current virtual time.

        A task becomes runnable when an event, a timer or a future wakes it;
        asyncio then queues its next step. The loop keeps yielding until that
        queue is empty, so the task sends its events at the current time.

        Returns:
            True if asyncio has callbacks ready to run (bounded by
            ``MAX_SETTLE_ROUNDS`` consecutive rounds at one instant).
        """
        loop = asyncio.get_running_loop()
        ready = getattr(loop, "_ready", None)  # CPython BaseEventLoop run queue
        if ready is None:  # other event-loop implementations: use the LP flags
            return any(status == BkSysCoLPStatus.READY for status in self._lp_status.values())
        if not ready:
            self._settle_rounds = 0
            return False
        if self._settle_rounds >= self.MAX_SETTLE_ROUNDS:
            logger.warning(f"Coroutines still runnable after {self._settle_rounds} rounds "
                           f"at t={self._current_time}; advancing time anyway")
            self._settle_rounds = 0
            return False
        self._settle_rounds += 1
        self.stats["settle_rounds"] += 1
        return True

    def _run_ready_coroutines(self) -> None:
        """Run one step of each ready coroutine.

        Args: None
        """
        ready_lps = [lp_id for lp_id, status in self._lp_status.items()
                    if status == BkSysCoLPStatus.READY]
        
        for lp_id in ready_lps:
            task = self._lp_coroutines.get(lp_id)
            if task and not task.done():
                try:
                    if task.done():
                        self._lp_status[lp_id] = BkSysCoLPStatus.TERMINATED
                        if self._on_lp_complete:
                            self._on_lp_complete(lp_id)
                        self.stats["coroutines_scheduled"] += 1
                except Exception as e:
                    logger.error(f"Coroutine LP {lp_id} error: {e}")
                    self._lp_status[lp_id] = BkSysCoLPStatus.TERMINATED
    
    def get_stats(self) -> tp.Dict:
        """Get simulation statistics.
        
        Returns:
            Dictionary with simulation statistics.
        """
        return dict(self.stats)
    
    def stop(self) -> None:
        """Stop the event loop.
        
        Args: None
        """
        self._running = False


class BkSysCoLogicalProcess(BkSysLogicalProcess):
    """
    Base class for Coroutine BkSysLogicalProcesses.
    Events are delivered via handle_event().
    The default handle_event implementation buffers events.
    
    Attributes:
        _event_loop: Reference to the associated BkSysCoEventLoop.
        _lookahead: Lookahead time for event scheduling.
    """

    def __init__(self, lp_id: int, initial_state: tp.Optional[BkSysLogicalProcessState] = None, **kwargs):
        """Initialize a BkSysCoLogicalProcess.
        
        Args:
            lp_id: Unique identifier for this logical process.
            initial_state: Optional initial state.
            **kwargs: Additional keyword arguments. Supports 'lookahead'.
        """
        super().__init__(lp_id, initial_state)
        self._event_loop: tp.Optional[BkSysCoEventLoop] = None
        self._lookahead = kwargs.get('lookahead', 0.001)
        self._pending_events: tp.List[Event] = []  # Buffer for events received while not waiting
    
    def set_event_loop(self, event_loop: BkSysCoEventLoop) -> None:
        """Set the event loop reference (called by dispatcher).
        
        Args:
            event_loop: The BkSysCoEventLoop to associate with this LP.
        """
        self._event_loop = event_loop
    
    def send_event(self, event: Event) -> None:
        """Send an event through the event loop.
        
        Args:
            event: The event to send.
        """
        if self._event_loop:
            self._event_loop.schedule_event(event)
        else:
            # Fallback to base class behavior
            super().send_event(event)
    
    
    def _create_future(self):
        """Create a new PDES future via the event loop.
        
        Returns:
            A new BkSysFuture instance.
            
        Raises:
            RuntimeError: If event loop is not set.
        """
        if not self._event_loop:
            raise RuntimeError("Event loop not set")
        return self._event_loop.create_future()
    
    async def advance_time(self, delta: float) -> float:
        """Advance virtual time by delta.
        
        Args:
            delta: Time delta to advance.
            
        Returns:
            New current virtual time.
            
        Raises:
            RuntimeError: If event loop is not set.
        """
        if not self._event_loop:
            raise RuntimeError("Event loop not set")
        return await self._event_loop.advance_time(self.lp_id, delta)
    
    def elapse_virt_time(self, delta: float) -> float:
        """Elapse the Local Virtual Time by a delta (local to this LP).
        
        Args:
            delta: Time delta to elapse (must be non-negative).
            
        Returns:
            New local virtual time.
            
        Raises:
            ValueError: If delta is negative.
        """
        if delta < 0:
            raise ValueError("Delta must be non-negative")
        self.local_virt_time += delta
        return self.local_virt_time
    
    def handle_event(self, event: Event) -> None:
        """Handle an incoming event by buffering it for wait_for consumption.
        The event is buffered and will be consumed by wait_for/wait_for_multiple.
        
        Args:
            event: The event to handle.
        """
        self._pending_events.append(event)
    
    async def wait_for(self, event_type: str, timeout: float = None) -> Event:
        """Wait for an event of the given type and wrap the event loop's wait_for_event.

        An event of this type that was buffered before the call (delivered
        while nobody waited) is returned at once.

        Args:
            event_type: Type of event to wait for.
            timeout: Optional timeout in virtual (simulation) seconds.

        Returns:
            The received event.

        Raises:
            TIMEOUT_ERROR: If timeout expires before event arrives.
            RuntimeError: If event loop is not set.
        """
        if not self._event_loop:
            raise RuntimeError("Event loop not set")
        buffered = self._take_pending([event_type])
        if buffered is not None:
            return buffered
        return await self._event_loop.wait_for_event(self.lp_id, event_type, timeout)

    def _take_pending(self, event_types: tp.List[str]) -> tp.Optional[Event]:
        """Remove and return the oldest buffered event of one of ``event_types``.

        Args:
            event_types: Accepted event types.

        Returns:
            The buffered event, or None if there is none.
        """
        for i, pending_event in enumerate(self._pending_events):
            if pending_event.event_type in event_types:
                return self._pending_events.pop(i)
        return None
    
    async def wait_until(self, target_time: float) -> float:
        """Wait until virtual time reaches target_time.
        
        Args:
            target_time: Target virtual time to wait for.
            
        Returns:
            Current virtual time (which will be >= target_time).
            
        Raises:
            RuntimeError: If event loop is not set.
        """
        if not self._event_loop:
            raise RuntimeError("Event loop not set")
        return await self._event_loop.wait_until_time(self.lp_id, target_time)
    
    async def wait_for_multiple(self, event_types: tp.List[str], timeout: float = None) -> Event:
        """Wait for any of multiple event types.
        
        Args:
            event_types: List of event types to wait for.
            timeout: Optional timeout in virtual (simulation) seconds.

        Returns:
            The first received event.

        Raises:
            TIMEOUT_ERROR: If timeout expires before any event arrives.
            RuntimeError: If event loop is not set.
        """
        if not self._event_loop:
            raise RuntimeError("Event loop not set")
        loop = self._event_loop

        # Check pending event
        buffered = self._take_pending(event_types)
        if buffered is not None:
            return buffered

        # One future per event type, plus an optional virtual-time timer
        futures = []
        for et in event_types:
            future = loop.create_future()
            loop._event_waiters[et].append((self.lp_id, future))
            futures.append((et, future))
        loop._lp_status[self.lp_id] = BkSysCoLPStatus.WAITING_EVENT
        loop._lp_waiting_for[self.lp_id] = event_types
        timer = loop._start_timer(self.lp_id, timeout)

        try:
            waitables = [f for _, f in futures] + ([timer] if timer is not None else [])
            await asyncio.wait(waitables, return_when=FIRST_COMPLETED)
            # Several types may have arrived at the same instant: return the
            # first and buffer the others so that none is lost.
            completed_events = [f.result() for _, f in futures if f.done() and not f.cancelled()]
            if not completed_events:
                raise TIMEOUT_ERROR(f"no event of {event_types} within {timeout} virtual seconds "
                                    f"(t={loop.current_time})")
            self._pending_events.extend(completed_events[1:])
            return completed_events[0]
        finally:
            if timer is not None:
                timer.cancel()
            for et, future in futures:
                if not future.done():
                    future.cancel()
                loop._remove_waiter(et, future)
            loop._lp_status[self.lp_id] = BkSysCoLPStatus.READY
    
    # Abstract method implementations
    def initialize(self) -> None:
        """Initialize is handled by coroutine_run."""
        pass
    
    def coroutine_run(self) -> tp.Awaitable[None]:
        """Main coroutine - must be implemented by subclasses."""
        raise NotImplementedError


# Export commonly used types
__all__ = [
    "BkSysCoLPStatus",
    "BkSysCoEventLoop",
    "BkSysCoLogicalProcess",
    "BkSysFuture",
    "CANCELLED_ERROR",
    "TIMEOUT_ERROR",
    "FIRST_COMPLETED",
    "FIRST_EXCEPTION",
    "ALL_COMPLETED",
]