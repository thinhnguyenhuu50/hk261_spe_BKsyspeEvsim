"""Regression tests for the fixes in bkitevsim (``python -m unittest tests.test_bkitevsim_fixes``).

All but two tests fail on the original framework (the FIFO tie test and the
"event before the deadline" test check behaviour that must stay correct).
Fixed defects:

* ``LadderQueue`` wrapped bucket indices modulo 1024, so events past
  ``1024 * bucket_width`` left the queue out of timestamp order;
* ``BkSysCoEventLoop`` advanced the clock after 3 asyncio rounds, so a task
  needing more rounds stamped its events at a later virtual time;
* ``wait_for`` / ``wait_for_multiple`` timeouts used wall-clock seconds, and
  the ``wait_for`` timeout path raised an undefined name;
* ``wait_for_multiple`` could return the same event twice, and ``wait_for``
  ignored an event buffered before the call;
* one wait status per LP: a coroutine that returned while a sibling of the
  same LP still waited, or a coroutine awaiting a plain future, left the LP
  "ready" and the clock never advanced again (livelock).

Livelock regressions are run under a watchdog so that they fail, not hang.
"""
import asyncio
import random
import threading
import time
import unittest

from bkitevsim.core import TIMEOUT_ERROR, BkSysCoEventLoop, BkSysCoLogicalProcess, Event
from bkitevsim.queues import LadderQueue


def run_loop(loop, seconds=20.0):
    """Run ``loop`` in a thread; raise instead of hanging if it never finishes."""
    outcome = {}

    def target():
        try:
            outcome["stats"] = loop.run()
        except BaseException as exc:  # re-raised in the test thread
            outcome["error"] = exc

    thread = threading.Thread(target=target, daemon=True)
    thread.start()
    thread.join(seconds)
    if thread.is_alive():
        raise AssertionError(f"event loop still running after {seconds} s (livelock)")
    if "error" in outcome:
        raise outcome["error"]
    return outcome["stats"]


class ProbeLP(BkSysCoLogicalProcess):
    """Test LP: runs ``body(self)`` as its coroutine and logs received events."""

    def __init__(self, lp_id, body=None):
        super().__init__(lp_id)
        self.body = body
        self.received = []
        self.notes = {}

    async def coroutine_run(self):
        if self.body is not None:
            await self.body(self)

    def handle_event(self, event):
        self.received.append(event)
        super().handle_event(event)  # default behaviour: buffer for wait_for

    @property
    def now(self):
        return self._event_loop.current_time

    def send(self, receiver, event_type, at):
        self.send_event(Event(timestamp=at, sender_id=self.lp_id, receiver_id=receiver,
                              event_type=event_type))


def build(end_time, *lps):
    """Register the LPs on a new event loop."""
    loop = BkSysCoEventLoop(end_time=end_time)
    for lp in lps:
        loop.register_lp(lp)
        lp.set_event_loop(loop)
    return loop


class LadderQueueTest(unittest.TestCase):

    def test_order_kept_beyond_one_ladder_cycle(self):
        queue = LadderQueue(bucket_width=1.0)  # one cycle used to be 1024 s
        rng = random.Random(1)
        times = [rng.uniform(0, 20_000) for _ in range(3000)]
        for t in times:
            queue.push(Event(timestamp=t, sender_id=1, receiver_id=1, event_type="X"))
        self.assertEqual([queue.pop().timestamp for _ in times], sorted(times))

    def test_equal_timestamps_stay_fifo(self):
        queue = LadderQueue(bucket_width=0.5)
        events = [Event(timestamp=t, sender_id=1, receiver_id=1, event_type=str(i))
                  for i, t in enumerate([2000.0, 3.0, 2000.0, 3.0])]
        for e in events:
            queue.push(e)
        self.assertEqual([queue.pop().event_type for _ in events], ["1", "3", "0", "2"])

    def test_pop_events_after(self):
        queue = LadderQueue(bucket_width=1.0)
        for t in (1.0, 1500.0, 3000.0, 5000.0):
            queue.push(Event(timestamp=t, sender_id=1, receiver_id=1, event_type="X"))
        later = sorted(e.timestamp for e in queue.pop_events_after(2000.0))
        self.assertEqual(later, [3000.0, 5000.0])
        self.assertEqual([queue.pop().timestamp for _ in range(2)], [1.0, 1500.0])

    def test_event_loop_delivers_in_order_with_default_width(self):
        rng = random.Random(7)
        times = [rng.uniform(0, 4000) for _ in range(500)]

        async def body(lp):
            for t in times:
                lp.send(lp.lp_id, "TICK", t)

        lp = ProbeLP(1, body)
        run_loop(build(5000.0, lp))
        self.assertEqual([e.timestamp for e in lp.received], sorted(times))


class VirtualTimeSchedulingTest(unittest.TestCase):

    def test_reaction_needing_many_rounds_keeps_its_timestamp(self):
        class ChainLP(ProbeLP):
            def handle_event(self, event):
                super().handle_event(event)
                if event.event_type == "PING":
                    asyncio.get_running_loop().create_task(self.chain())

            async def chain(self):
                for _ in range(8):
                    await asyncio.sleep(0)
                self.send(self.lp_id, "PONG", self.now)

        async def body(lp):
            lp.send(lp.lp_id, "PING", 1.0)
            lp.send(lp.lp_id, "LATER", 5.0)

        lp = ChainLP(1, body)
        run_loop(build(10.0, lp))
        pong = [e.timestamp for e in lp.received if e.event_type == "PONG"]
        self.assertEqual(pong, [1.0])

    def test_sibling_coroutine_returning_early_does_not_stop_the_clock(self):
        # At t=2 ``short`` returns while ``long`` is already waiting for t=6.
        async def short(lp):
            await lp.advance_time(2.0)

        async def long(lp):
            await lp.advance_time(1.0)
            await lp.advance_time(5.0)
            lp.notes["long_done"] = lp.now

        async def body(lp):
            await asyncio.gather(short(lp), long(lp))

        lp = ProbeLP(1, body)
        run_loop(build(100.0, lp))
        self.assertEqual(lp.notes["long_done"], 6.0)

    def test_awaiting_a_plain_future_does_not_livelock(self):
        class WakeLP(ProbeLP):
            def handle_event(self, event):
                super().handle_event(event)
                if event.event_type == "WAKE":
                    self.future.set_result(self.now)

        async def body(lp):
            lp.future = lp._event_loop.create_future()
            lp.notes["woken_at"] = await lp.future
            lp.notes["resumed_at"] = lp.now

        async def sender(lp):
            lp.send(1, "WAKE", 3.0)

        waker = WakeLP(1, body)
        run_loop(build(10.0, waker, ProbeLP(2, sender)))
        self.assertEqual((waker.notes["woken_at"], waker.notes["resumed_at"]), (3.0, 3.0))

    def test_end_of_run_is_reported_correctly(self):
        async def body(lp):
            await lp.advance_time(1.0)

        loop = build(10.0, ProbeLP(1, body))
        with self.assertLogs("bkitevsim.core.logical_coProcess", level="INFO") as logs:
            run_loop(loop)
        self.assertTrue(any("All LPs terminated" in line for line in logs.output))
        self.assertFalse(any("stranded" in line for line in logs.output))


class WaitForTest(unittest.TestCase):

    def test_wait_for_timeout_is_virtual(self):
        async def body(lp):
            try:
                await lp.wait_for("PING", timeout=5.0)
            except TIMEOUT_ERROR:
                lp.notes["timeout_at"] = lp.now

        lp = ProbeLP(1, body)
        start = time.perf_counter()
        run_loop(build(100.0, lp))
        self.assertEqual(lp.notes["timeout_at"], 5.0)
        self.assertLess(time.perf_counter() - start, 2.0)  # not 5 wall-clock seconds

    def test_wait_for_returns_event_before_deadline(self):
        async def body(lp):
            event = await lp.wait_for("PING", timeout=10.0)
            lp.notes["got"] = (event.timestamp, lp.now)

        async def sender(lp):
            lp.send(1, "PING", 2.0)

        waiter = ProbeLP(1, body)
        loop = build(100.0, waiter, ProbeLP(2, sender))
        run_loop(loop)
        self.assertEqual(waiter.notes["got"], (2.0, 2.0))
        self.assertEqual(loop.current_time, 2.0)  # the cancelled timer did not move the clock

    def test_wait_for_returns_event_buffered_before_the_call(self):
        async def body(lp):
            await lp.advance_time(5.0)  # PING arrives at t=1 while nobody waits
            event = await lp.wait_for("PING", timeout=1.0)
            lp.notes["got"] = (event.timestamp, lp.now)

        async def sender(lp):
            lp.send(1, "PING", 1.0)

        waiter = ProbeLP(1, body)
        run_loop(build(100.0, waiter, ProbeLP(2, sender)))
        self.assertEqual(waiter.notes["got"], (1.0, 5.0))

    def test_wait_for_multiple_timeout_is_virtual(self):
        async def body(lp):
            try:
                await lp.wait_for_multiple(["A", "B"], timeout=3.0)
            except TIMEOUT_ERROR:
                lp.notes["timeout_at"] = lp.now

        lp = ProbeLP(1, body)
        run_loop(build(100.0, lp))
        self.assertEqual(lp.notes["timeout_at"], 3.0)

    def test_wait_for_multiple_does_not_return_an_event_twice(self):
        async def body(lp):
            first = await lp.wait_for_multiple(["PING", "PONG"])
            lp.notes["first"] = first.timestamp
            try:
                again = await lp.wait_for_multiple(["PING", "PONG"], timeout=5.0)
                lp.notes["second"] = again.timestamp
            except TIMEOUT_ERROR:
                lp.notes["second"] = "timeout"

        async def sender(lp):
            lp.send(1, "PING", 1.0)

        waiter = ProbeLP(1, body)
        run_loop(build(100.0, waiter, ProbeLP(2, sender)))
        self.assertEqual((waiter.notes["first"], waiter.notes["second"]), (1.0, "timeout"))
        self.assertEqual(waiter._pending_events, [])


if __name__ == "__main__":
    unittest.main(verbosity=2)
