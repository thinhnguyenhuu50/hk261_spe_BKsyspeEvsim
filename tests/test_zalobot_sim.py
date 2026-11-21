"""Unit tests for the Zalo-bot simulator (run: python -m unittest discover -s tests)."""
from __future__ import annotations

import asyncio
import logging
import math
import unittest

from bkitevsim.core import BkSysCoEventLoop, BkSysCoLogicalProcess, Event
from bkitevsim.queues.ladder_queue import LadderQueue
from bkitevsim.models import MM1Station as FrameworkMM1Station, QueueStationLP

from zalobot_sim import analytic
from zalobot_sim.config import BotConfig
from zalobot_sim.engine import SimEventLoop, SimLP, quiet_framework_logs
from zalobot_sim.model import run
from zalobot_sim.stations import MM1Station as AppMM1Station
from zalobot_sim.stats import TimeAverage, mean_ci, percentile
from zalobot_sim.validate import CASES, run_station_case

quiet_framework_logs()
logging.getLogger("zalobot_sim").setLevel(logging.WARNING)

SHORT = dict(horizon=300.0, warmup=30.0, drain=120.0)


class AnalyticTest(unittest.TestCase):
    """Closed-form formulas against textbook values and each other."""

    def test_erlang_b_known_value(self):
        self.assertAlmostEqual(analytic.erlang_b(8, 5.0), 0.0700, places=4)
        self.assertAlmostEqual(analytic.erlang_b(4, 2.5), 0.1499, places=4)

    def test_mm1(self):
        r = analytic.mm1(8.0, 10.0)
        self.assertAlmostEqual(r["L"], 4.0)
        self.assertAlmostEqual(r["W"], 0.5)

    def test_mmck_reduces_to_special_cases(self):
        self.assertAlmostEqual(analytic.mmnn(1.0, 0.4, 4)["p_block"],
                               analytic.erlang_b(4, 2.5), places=12)
        big_k = analytic.mmck(10.0, 1 / 0.15, 2, 400)
        self.assertAlmostEqual(big_k["W"], analytic.mmc(10.0, 1 / 0.15, 2)["W"], places=6)
        one = analytic.mm1k(45.0, 50.0, 20)
        self.assertAlmostEqual(one["p_block"], 0.1 * 0.9 ** 20 / (1 - 0.9 ** 21), places=10)

    def test_unstable_queue_is_infinite(self):
        self.assertTrue(math.isinf(analytic.mm1(5.0, 5.0)["L"]))


class StatsTest(unittest.TestCase):
    """Statistics helpers."""

    def test_time_average_respects_window(self):
        ta = TimeAverage(10.0, 20.0)
        ta.update(0.0, 4.0)   # value 4 before the window: ignored
        ta.update(15.0, 2.0)  # 4 on [10,15), 2 on [15,20)
        self.assertAlmostEqual(ta.mean(30.0), 3.0)

    def test_percentile_and_ci(self):
        self.assertAlmostEqual(percentile([1, 2, 3, 4, 5], 50), 3.0)
        mean, half = mean_ci([1.0, 2.0, 3.0])
        self.assertAlmostEqual(mean, 2.0)
        self.assertAlmostEqual(half, 4.303 * 1 / math.sqrt(3), places=3)


class _SlowReactor(SimLP):
    """On PING, needs several asyncio rounds before it answers (like nested awaits)."""

    def __init__(self):
        super().__init__(2, "slow")
        self.answer_time = None

    def handle_event(self, event: Event) -> None:
        if event.event_type == "PING":
            asyncio.get_running_loop().create_task(self._react())
        elif event.event_type == "PONG":
            self.answer_time = event.timestamp

    async def _react(self):
        for _ in range(6):  # six asyncio rounds, more than the base loop's three
            await asyncio.sleep(0)
        self.emit(self.lp_id, "PONG")


class _Pinger(SimLP):
    """Sends PING at t=1 and keeps a far-away timer so the clock can move on."""

    async def coroutine_run(self):
        self.emit(2, "PING", delay=1.0)
        self.emit(1, "TICK", delay=50.0)

    def handle_event(self, event):
        pass


class EngineTest(unittest.TestCase):
    """The settle fix of SimEventLoop."""

    def _answer_time(self, loop):
        pinger, slow = _Pinger(1, "pinger"), _SlowReactor()
        for lp in (pinger, slow):
            loop.register_lp(lp)
            lp.set_event_loop(loop)
        loop.run()
        return slow.answer_time

    def test_base_loop_answers_late_but_sim_loop_on_time(self):
        late = self._answer_time(BkSysCoEventLoop(end_time=100.0, bucket_width=0.1))
        on_time = self._answer_time(SimEventLoop(end_time=100.0))
        self.assertGreater(late, 1.0)        # clock moved on before the task finished
        self.assertAlmostEqual(on_time, 1.0)  # reaction stays at the PING time

    def test_raw_ladder_queue_wraps(self):
        """Documents the framework defect: with width 1, t=1025.5 pops before t=5.5."""
        q = LadderQueue(bucket_width=1.0)
        for t in (5.5, 1025.5):
            q.push(Event(timestamp=t, sender_id=1, receiver_id=1, event_type="X"))
        self.assertEqual(q.pop().timestamp, 1025.5)  # out of order

    def test_bucket_width_avoids_wrap(self):
        loop = SimEventLoop(end_time=5000.0)
        self.assertLess(5000.0 / loop.bucket_width, 1024)


class StationTest(unittest.TestCase):
    """Isolated stations against theory (loose bounds, short runs)."""

    def test_queue_models_are_framework_lps_and_keep_app_compatibility(self):
        self.assertIs(FrameworkMM1Station, AppMM1Station)
        self.assertTrue(issubclass(FrameworkMM1Station, QueueStationLP))
        self.assertTrue(issubclass(QueueStationLP, BkSysCoLogicalProcess))

    def test_erlang_loss_station(self):
        case = next(c for c in CASES if c.kendall == "M/M/n/n")
        r = run_station_case(case, seed=5, jobs=8000)
        self.assertAlmostEqual(r["p_block"], analytic.erlang_b(4, 2.5), delta=0.03)
        self.assertEqual(r["causality_violations"], 0)

    def test_mm1k_blocks_and_conserves(self):
        case = next(c for c in CASES if c.kendall == "M/M/1/K")
        r = run_station_case(case, seed=6, jobs=8000)
        self.assertGreater(r["total_rejected"], 0)
        self.assertEqual(r["total_arrivals"],
                         r["total_rejected"] + r["completed"] + r["cancelled"] + r["in_system_end"])


class BotModelTest(unittest.TestCase):
    """Full network: async lifecycle, routing and determinism."""

    def test_baseline_run_is_consistent(self):
        res = run(BotConfig(**SHORT))
        asy, st = res["async"], res["stations"]
        self.assertEqual(res["engine"]["causality_violations"], 0)
        self.assertEqual(asy["tasks_created"], asy["tasks_done"])
        self.assertEqual(asy["pending_futures"], 0)
        d = asy["dispatched"]
        self.assertEqual(st["db-read-pool"]["total_arrivals"], d["tra"] + 2 * d["tomtat"])
        self.assertEqual(st["llm-api"]["total_arrivals"], d["ask"] + d["tomtat"])
        self.assertEqual(res["end_to_end"]["pending"], 0)

    def test_same_seed_same_result(self):
        a = run(BotConfig(seed=7, **SHORT))["end_to_end"]
        b = run(BotConfig(seed=7, **SHORT))["end_to_end"]
        self.assertEqual(a["loss_ratio"], b["loss_ratio"])
        self.assertEqual(a["per_class"]["tra"]["rt_mean"], b["per_class"]["tra"]["rt_mean"])

    def test_timeout_cancels_llm_request_and_frees_slot(self):
        res = run(BotConfig(llm_timeout=1.0, **SHORT))
        asy, llm = res["async"], res["stations"]["llm-api"]
        self.assertGreater(asy["timeouts"], 0)
        self.assertEqual(asy["timeouts"], asy["cancels_sent"])
        self.assertEqual(asy["cancels_sent"], llm["cancelled"])
        self.assertEqual(llm["in_system_end"], 0)
        self.assertGreater(res["end_to_end"]["per_class"]["ask"]["outcomes"]["llm_timeout"], 0)

    def test_more_llm_slots_reduce_loss(self):
        small = run(BotConfig(llm_slots=2, **SHORT))["end_to_end"]["loss_ratio"]
        large = run(BotConfig(llm_slots=10, **SHORT))["end_to_end"]["loss_ratio"]
        self.assertLess(large, small)

    def test_bad_config_rejected(self):
        with self.assertRaises(ValueError):
            BotConfig(command_mix={"chat": 0.5, "ask": 0.2})
        with self.assertRaises(ValueError):
            BotConfig(warmup=500.0, horizon=100.0)


if __name__ == "__main__":
    unittest.main()
