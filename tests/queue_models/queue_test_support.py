"""Shared simulation and verification helpers for individual queue models."""
from __future__ import annotations

import logging
import math
import random
import unittest
from typing import Any, Dict, Type

from bkitevsim.core import (
    BkSysCoLogicalProcess,
    Event,
    Simulation,
    SimulationOptions,
)
from bkitevsim.models.queueing import (
    QueueEventType,
    QueueJob,
    QueueStationLP,
    QueueStationReply,
)

logger = logging.getLogger("queue_model_tests")
logger.setLevel(logging.INFO)
logging.getLogger("bkitevsim").setLevel(logging.ERROR)
if not logger.handlers:
    handler = logging.StreamHandler()
    handler.setFormatter(logging.Formatter("%(message)s"))
    logger.addHandler(handler)


class PoissonArrivalLP(BkSysCoLogicalProcess):
    """Generate Poisson arrivals and collect this station's completion replies."""

    def __init__(
        self,
        lp_id: int,
        station_id: int,
        arrival_rate: float,
        horizon: float,
        seed: int,
        trace_limit: int = 25,
    ) -> None:
        super().__init__(lp_id)
        self.station_id = station_id
        self.arrival_rate = arrival_rate
        self.horizon = horizon
        self.rng = random.Random(seed)
        self.trace_limit = trace_limit
        self.generated = 0
        self.completed = 0
        self.rejected = 0

    async def coroutine_run(self) -> None:
        """Schedule arrivals with exponentially distributed inter-arrival times."""
        while True:
            gap = self.rng.expovariate(self.arrival_rate)
            if self._event_loop is None or self.now + gap >= self.horizon:
                break
            await self.advance_time(gap)
            self.generated += 1
            job = QueueJob(kind="test-job", reply_to=self.lp_id)
            event = Event(
                timestamp=self.now,
                sender_id=self.lp_id,
                receiver_id=self.station_id,
                event_type=QueueEventType.JOB_ARRIVAL,
                payload=job,
            )
            self.send_event(event)
            if self.generated <= self.trace_limit:
                logger.info(
                    "  t=%8.3f arrival #%d -> station %d",
                    self.now,
                    self.generated,
                    self.station_id,
                )
        logger.info("  source stopped at t=%.3f after %d arrivals", self.now, self.generated)

    def handle_event(self, event: Event) -> None:
        """Count and briefly log results sent back by the station."""
        reply: QueueStationReply = event.payload
        if event.event_type == QueueEventType.JOB_DONE:
            self.completed += 1
            result = "completed"
        elif event.event_type == QueueEventType.JOB_REJECTED:
            self.rejected += 1
            result = "rejected"
        else:
            super().handle_event(event)
            return

        if self.completed + self.rejected <= self.trace_limit:
            logger.info(
                "  t=%8.3f job #%d %s at %s",
                self.now,
                reply.job.job_id,
                result,
                reply.station,
            )

    @property
    def now(self) -> float:
        return self._event_loop.current_time if self._event_loop else 0.0


def _steady_state(
    arrival_rate: float,
    mean_service: float,
    servers: float,
    capacity: float,
) -> Dict[str, float]:
    """Compute birth-death steady-state expectations for an M/M/c/K station."""
    service_rate = 1.0 / mean_service
    max_state = int(capacity) if math.isfinite(capacity) else 10_000
    weights = [1.0]
    for state in range(1, max_state + 1):
        death_rate = min(state, servers) * service_rate
        weights.append(weights[-1] * arrival_rate / death_rate)
        if (
            not math.isfinite(capacity)
            and state > servers
            and weights[-1] < max(weights) * 1e-14
        ):
            break

    normalizer = sum(weights)
    probabilities = [weight / normalizer for weight in weights]
    expected_n = sum(state * p for state, p in enumerate(probabilities))
    expected_q = (
        0.0
        if math.isinf(servers)
        else sum(max(0, state - int(servers)) * p for state, p in enumerate(probabilities))
    )
    expected_busy = sum(min(state, servers) * p for state, p in enumerate(probabilities))
    expected_U = expected_busy if math.isinf(servers) else expected_busy / servers
    p_B = probabilities[-1] if math.isfinite(capacity) else 0.0
    lam_eff = arrival_rate * (1.0 - p_B)
    expected_r = expected_n / lam_eff if lam_eff > 0 else 0.0
    expected_w = expected_q / lam_eff if lam_eff > 0 else 0.0
    return {
        # Standard Slide pe1-pe10 notation (PGS.TS. Tran Van Hoai)
        "U": expected_U,
        "p_B": p_B,
        "E[n]": expected_n,
        "E[nq]": expected_q,
        "E[r]": expected_r,
        "E[w]": expected_w,
        # Programmatic snake_case identifiers
        "E_n": expected_n,
        "E_nq": expected_q,
        "E_r": expected_r,
        "E_w": expected_w,
        "lam_eff": lam_eff,
    }


def run_queue_model_test(
    test_case: unittest.TestCase,
    station_type: Type[QueueStationLP],
    *,
    kendall: str,
    arrival_rate: float,
    mean_service: float,
    servers: float,
    capacity: float,
    station_params: Dict[str, Any],
    seed: int = 2026,
) -> None:
    """Run one station with a Poisson source and verify behavior and statistics."""
    horizon = 6000.0 / arrival_rate
    warmup = horizon * 0.1
    drain = 100.0 * mean_service
    end_time = horizon + drain

    simulation = Simulation(
        SimulationOptions(
            end_time=end_time,
            dispatcher="sequential",
            # About 1000 ladder buckets over the run (bucket width only affects speed).
            bucket_width=max(end_time / 1000.0, 1e-3),
        ),
        models={"station": station_type, "source": PoissonArrivalLP},
    )
    station = simulation.create_lp(
        lp_id=2,
        model_name="station",
        name=kendall,
        mean_service=mean_service,
        window=(warmup, horizon),
        seed=seed + 1,
        **station_params,
    )
    source = simulation.create_lp(
        lp_id=1,
        model_name="source",
        station_id=station.lp_id,
        arrival_rate=arrival_rate,
        horizon=horizon,
        seed=seed,
    )

    logger.info(
        "\n=== %s: lambda=%.3f, mu=%.3f, c=%s, K=%s ===",
        kendall,
        arrival_rate,
        1.0 / mean_service,
        servers,
        capacity,
    )
    stats = simulation.run()
    result = station.summary()
    expected = _steady_state(arrival_rate, mean_service, servers, capacity)
    conservation_total = (
        result["total_rejected"]
        + result["completed"]
        + result["cancelled"]
        + result["in_system_end"]
    )

    logger.info(
        "  events=%d, generated=%d, arrivals=%d, completed=%d, rejected=%d",
        stats["events_processed"],
        source.generated,
        result["total_arrivals"],
        result["completed"],
        result["total_rejected"],
    )
    logger.info(
        "  U measured/expected=%.3f/%.3f, p_B measured/expected=%.3f/%.3f, "
        "E_n=%.3f (expected %.3f)",
        result["U"],
        expected["U"],
        result["p_B"],
        expected["p_B"],
        result["E_n"],
        expected["E_n"],
    )
    logger.info("  checks: conservation, capacity, and steady-state metrics")

    test_case.assertGreater(stats["events_processed"], 0)
    test_case.assertEqual(result["total_arrivals"], source.generated)
    test_case.assertEqual(source.completed, result["completed"])
    test_case.assertEqual(source.rejected, result["total_rejected"])
    test_case.assertEqual(conservation_total, result["total_arrivals"])
    test_case.assertLessEqual(result["in_system_end"], capacity)

    if math.isfinite(capacity):
        test_case.assertAlmostEqual(result["p_B"], expected["p_B"], delta=0.04)
    # M/M/inf reports mean number busy (E[n_s]) in its U field, rather than a
    # per-server utilization (there is no finite server count to divide by).
    test_case.assertAlmostEqual(result["U"], expected["U"], delta=0.15)
