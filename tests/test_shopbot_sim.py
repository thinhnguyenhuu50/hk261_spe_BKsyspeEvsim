"""Verification tests of the shop chatbot simulator (``python -m unittest tests.test_shopbot_sim``).

Techniques (Jain ch. 25, lecture pe7): deterministic models and simplified
cases with hand-computed traces, anti-bugging checks, degeneracy tests,
causality of the event trace, seed reproducibility and a quick comparison
with the analytic Jackson-network values.
"""
import asyncio
import math
import random
import unittest

from bkitevsim.models import QueueEventType
from shopbot_sim import ShopBotConfig, create_shopbot_sim
from shopbot_sim import analytic
from shopbot_sim.engine import ShopEventLoop, ShopLP, quiet_framework_logs
from shopbot_sim.model import Outcome

quiet_framework_logs()

# Mean service times of design Table 2.2.
CLS, LLM, READ, REPLY, WRITE = 0.02, 2.0, 0.2, 0.3, 0.05


class FixedRandom:
    """Stand-in for ``random.Random``: every service takes its mean, uniforms are scripted."""

    def __init__(self, uniforms=()):
        """Return the scripted uniforms first, then 0.5."""
        self.uniforms = list(uniforms)

    def expovariate(self, rate):
        """Return the mean 1/rate instead of an exponential sample."""
        return 1.0 / rate

    def random(self):
        """Return the next scripted uniform."""
        return self.uniforms.pop(0) if self.uniforms else 0.5


def deterministic_net(script, bot_uniforms=(), llm_uniforms=(), **changes):
    """Build a network with deterministic service times and a scripted workload.

    ``bot_uniforms`` drive the "needs data" decision (u < p: read the database);
    ``llm_uniforms`` drive the LLM failures (u < f: the call fails).
    """
    cfg = ShopBotConfig(**{"warmup": 0.0, "window": 50.0, "drain": 50.0, **changes})
    net = create_shopbot_sim(cfg, script=script, trace_keep=10_000)
    for name, station in net.stations.items():
        station.rng = FixedRandom(llm_uniforms if name == "llm" else ())
    net.bot.rng = FixedRandom(bot_uniforms)
    return net


class DeterministicTraceTest(unittest.TestCase):
    """Hand-computed timelines (deterministic models, simplified cases, trace)."""

    def test_single_question_s2(self):
        net = deterministic_net([(1.0, True)])
        result = net.run()
        msg = net.chats.messages[0]
        self.assertEqual((msg.outcome, msg.llm_calls, msg.reads), (Outcome.ANSWERED, 1, 0))
        self.assertAlmostEqual(msg.t_shown, 1.0 + CLS + LLM + REPLY)
        self.assertAlmostEqual(msg.t_stored, 1.0 + CLS + LLM + REPLY + WRITE)
        types = [e.event_type for e in net.loop.trace.trace]
        self.assertEqual(types[:4], ["CHAT_MESSAGE", QueueEventType.JOB_ARRIVAL,
                                     QueueEventType.SERVICE_DONE, QueueEventType.JOB_DONE])
        self.assertTrue(result["check_ok"])

    def test_question_with_two_reads_s3(self):
        net = deterministic_net([(1.0, True)], bot_uniforms=[0.0, 0.0, 0.9])
        net.run()
        msg = net.chats.messages[0]
        self.assertEqual((msg.service, msg.llm_calls, msg.reads), ("S3", 3, 2))
        self.assertAlmostEqual(msg.t_shown, 1.0 + CLS + 3 * LLM + 2 * READ + REPLY)

    def test_llm_failure_shows_error_notice(self):
        net = deterministic_net([(1.0, True)], llm_uniforms=[0.0])
        result = net.run()
        msg = net.chats.messages[0]
        self.assertEqual((msg.outcome, msg.llm_calls), (Outcome.LLM_ERROR, 1))
        self.assertAlmostEqual(msg.t_shown, 1.0 + CLS + LLM + REPLY)
        self.assertFalse(math.isnan(msg.t_stored))  # the failed answer is stored too
        self.assertEqual(net.stations["llm"].failed, 1)
        self.assertTrue(result["check_ok"])

    def test_bot_does_not_block_on_llm(self):
        # A normal message sent while a question waits for the LLM is stored at once.
        net = deterministic_net([(1.0, True), (1.5, False)])
        net.run()
        question, message = net.chats.messages
        self.assertAlmostEqual(message.t_stored, 1.5 + CLS + WRITE)
        self.assertLess(message.t_stored, question.t_shown)
        self.assertAlmostEqual(question.t_shown, 1.0 + CLS + LLM + REPLY)

    def test_fcfs_wait_at_llm(self):
        net = deterministic_net([(1.0, True), (1.0, True)], c_llm=1)
        net.run()
        first, second = net.chats.messages
        self.assertAlmostEqual(first.response_time, CLS + LLM + REPLY)
        # The second waits CLS at the Classifier, then for the first LLM call.
        self.assertAlmostEqual(second.response_time, 2 * CLS + LLM + REPLY + (LLM - CLS))

    def test_database_read_releases_llm_server(self):
        # c_LLM = 1. Q1 needs data: while Q1 reads, Q2 gets the LLM server.
        net = deterministic_net([(1.0, True), (1.5, True)], c_llm=1,
                                bot_uniforms=[0.0, 0.9, 0.9])
        net.run()
        q1, q2 = net.chats.messages
        t_q2_llm = 1.0 + CLS + LLM                  # Q2 starts when Q1 leaves for Read DB
        self.assertAlmostEqual(q2.t_shown, t_q2_llm + LLM + REPLY)
        self.assertAlmostEqual(q1.t_shown, t_q2_llm + LLM + LLM + REPLY)  # Q1 queues behind Q2
        self.assertEqual((q1.reads, q2.reads), (1, 0))


class TaskLifecycleTest(unittest.TestCase):
    """Timeouts, cancellation and the virtual-time event loop."""

    def test_timeout_withdraws_llm_job(self):
        net = deterministic_net([(1.0, True)], llm_timeout=1.0)
        result = net.run()
        msg = net.chats.messages[0]
        self.assertEqual(msg.outcome, Outcome.TIMEOUT)
        self.assertAlmostEqual(msg.t_shown, 1.0 + CLS + 1.0 + REPLY)
        llm = net.stations["llm"]
        self.assertEqual((llm.cancelled, llm.completed), (1, 0))
        self.assertEqual(net.bot.lifecycle["jobs_withdrawn"], 1)
        self.assertTrue(result["check_ok"])

    def test_question_in_flight_is_cancelled_at_end(self):
        net = deterministic_net([(9.0, True)], window=10.0, drain=0.0)
        result = net.run()
        msg = net.chats.messages[0]
        self.assertEqual(msg.outcome, Outcome.CANCELLED)
        self.assertEqual(net.bot.lifecycle["tasks_cancelled"], 1)
        self.assertEqual(net.stations["llm"].cancelled, 1)
        self.assertTrue(result["check_station"])
        self.assertEqual(net.bot.outstanding["llm"], 0)

    def test_clock_waits_for_long_coroutine_chains(self):
        class ChainLP(ShopLP):
            """Reacts to PING with a task that needs several asyncio rounds."""

            def __init__(self):
                super().__init__(1, "chain")
                self.pong = []

            async def coroutine_run(self):
                self.emit(self.lp_id, "PING", delay=1.0)
                self.emit(self.lp_id, "LATER", delay=5.0)

            def handle_event(self, event):
                if event.event_type == "PING":
                    asyncio.get_running_loop().create_task(self.chain())
                elif event.event_type == "PONG":
                    self.pong.append(event.timestamp)

            async def chain(self):
                for _ in range(8):
                    await asyncio.sleep(0)
                self.emit(self.lp_id, "PONG")

        loop = ShopEventLoop(end_time=10.0)
        lp = ChainLP()
        loop.register_lp(lp)
        lp.set_event_loop(loop)
        loop.run()
        self.assertEqual(lp.pong, [1.0])
        self.assertEqual(loop.trace.violations, 0)

    def test_ladder_queue_keeps_order_up_to_end_time(self):
        loop = ShopEventLoop(end_time=20000.0)
        rng = random.Random(1)
        times = [rng.uniform(0, 20000.0) for _ in range(3000)]
        from bkitevsim.core import Event
        for t in times:
            loop.schedule_event(Event(timestamp=t, sender_id=1, receiver_id=1, event_type="X"))
        popped = [loop._event_queue.pop().timestamp for _ in times]
        self.assertEqual(popped, sorted(times))


class PoissonRunTest(unittest.TestCase):
    """Anti-bugging checks, degeneracy, reproducibility and theory on random runs."""

    SHORT = {"warmup": 200.0, "window": 1500.0, "drain": 200.0}

    def run_cfg(self, **changes):
        cfg = ShopBotConfig(**{**self.SHORT, **changes})
        net = create_shopbot_sim(cfg)
        return net, net.run()

    def test_conservation_and_causality(self):
        net, result = self.run_cfg()
        self.assertTrue(result["check_ok"], result)
        self.assertEqual(result["causality_violations"], 0)
        self.assertEqual(result["unfinished"], 0)
        self.assertEqual(net.bot.lifecycle["tasks_created"], net.bot.lifecycle["tasks_done"])

    def test_no_questions_when_q_is_zero(self):
        net, result = self.run_cfg(q=0.0)
        for node in ("llm", "read", "reply"):
            self.assertEqual(net.stations[node].total_arrivals, 0)
        self.assertEqual(result["questions"], 0)
        self.assertTrue(result["check_ok"])

    def test_no_reads_when_p_is_zero(self):
        net, result = self.run_cfg(p=0.0)
        self.assertEqual(net.stations["read"].total_arrivals, 0)
        self.assertEqual(result["n_S3"], 0)
        self.assertTrue(result["check_ok"])

    def test_same_seed_same_result(self):
        _, a = self.run_cfg(seed=7)
        _, b = self.run_cfg(seed=7)
        _, c = self.run_cfg(seed=8)
        keys = ("messages", "E_R_S2", "E_R_S3", "llm_U")
        self.assertEqual([a[k] for k in keys], [b[k] for k in keys])
        self.assertNotEqual(a["E_R_S3"], c["E_R_S3"])

    def test_close_to_analytic_values(self):
        cfg = ShopBotConfig(warmup=500.0, window=4000.0, drain=300.0)
        result = create_shopbot_sim(cfg).run()
        th = analytic.analyze(cfg)
        for metric, tol in (("E_R_S2", 0.05), ("E_R_S3", 0.05), ("P_err", 0.25)):
            self.assertAlmostEqual(result[metric] / th[metric], 1.0, delta=tol, msg=metric)
        for node in ("classifier", "llm", "read", "write"):
            self.assertAlmostEqual(result[f"{node}_U"] / th["nodes"][node]["U"], 1.0,
                                   delta=0.05, msg=node)


class AnalyticTest(unittest.TestCase):
    """The analytic module reproduces the numbers of the design document."""

    def test_design_section_2_numbers(self):
        cfg = ShopBotConfig()
        rates = analytic.traffic(cfg)
        self.assertAlmostEqual(rates["llm"], 2.97, places=2)            # section 2.2.1
        self.assertAlmostEqual(rates["llm"] * cfg.s_llm, 5.94, places=2)
        th = analytic.analyze(cfg)
        self.assertAlmostEqual(th["min_R_S2"], 2.32, places=2)          # section 2.1
        self.assertAlmostEqual(th["min_R_S3"], 6.68, places=2)
        self.assertAlmostEqual(th["reads_S3"], 1.98, places=2)
        limits = analytic.stability_limit(cfg)                         # section 2.3
        self.assertAlmostEqual(limits["classifier"], 50.0)
        self.assertAlmostEqual(limits["write"], 20.0)
        self.assertAlmostEqual(limits["read"], 34.0, places=0)
        self.assertAlmostEqual(limits["llm"], 6.73, places=2)
        self.assertEqual(th["bottleneck"], "llm")

    def test_erlang_c_reduces_to_mm1(self):
        self.assertAlmostEqual(analytic.erlang_c(1, 0.7), 0.7)

    def test_invalid_parameters_are_rejected(self):
        with self.assertRaises(ValueError):
            ShopBotConfig(f=1.0)
        with self.assertRaises(ValueError):
            ShopBotConfig().with_lambda(5.25)


if __name__ == "__main__":
    unittest.main(verbosity=2)
