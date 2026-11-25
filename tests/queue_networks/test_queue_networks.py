"""Fast unit tests for arbitrary queueing networks in bkitevsim.

Covers:
  1. Open Tandem Network (M/M/1 -> M/M/2 -> M/M/inf, Burke's Theorem)
  2. Open Feedforward DAG (Split & Merge)
  3. Open Self-Feedback Network (M/M/1 with p_11 = 0.4, Jackson's Theorem)
  4. Open Multi-Node Cycle Feedback Network with multiple external sources
  5. Non-Jackson Finite-Capacity Loss Tandem (M/M/1/3 -> M/M/1/3 vs exact CTMC)
  6. Closed Queueing Network (Central Server Model vs exact MVA)
  7. Network Constraint Validation (routing, stability, closed capacity, LadderQueue)
"""
from __future__ import annotations

import logging
import math
import unittest
from typing import Dict, List, Optional, Tuple, Type

from bkitevsim.core import Simulation, SimulationOptions
from bkitevsim.models import (
    INF,
    ClosedNetworkSeederLP,
    MM1KStation,
    MM1Station,
    MMcStation,
    MMInfStation,
    NetworkSinkLP,
    NetworkSourceLP,
    QueueStationLP,
    validate_network_constraints,
)
from tests.queue_networks.network_solvers import (
    StationSpec,
    solve_closed_mva,
    solve_finite_tandem_ctmc,
    solve_open_jackson,
)

logging.getLogger("bkitevsim").setLevel(logging.ERROR)


def _run_open_network(
    station_defs: List[Tuple[Type[QueueStationLP], Dict]],
    gamma: List[float],
    P: List[List[float]],
    *,
    expected_ext_arrivals: float = 8000.0,
    seed: int = 2026,
    drain_factor: float = 150.0,
) -> Dict:
    """Build and run an arbitrary open queueing network simulation."""
    gamma_total = sum(gamma)
    horizon = expected_ext_arrivals / gamma_total
    warmup = horizon * 0.1
    max_s = max(d["mean_service"] for _, d in station_defs)
    drain = drain_factor * max_s
    end_time = horizon + drain
    bucket_width = max(end_time / 1000.0, 1e-3)

    models: Dict[str, Type] = {
        "source": NetworkSourceLP,
        "sink": NetworkSinkLP,
    }
    for idx, (cls, _) in enumerate(station_defs):
        models[f"st_{idx}"] = cls

    sim = Simulation(
        SimulationOptions(
            end_time=end_time,
            dispatcher="sequential",
            bucket_width=bucket_width,
        ),
        models=models,
    )

    sink_id = 1000
    sink = sim.create_lp(lp_id=sink_id, model_name="sink", window=(warmup, horizon))

    station_ids = [100 + i for i in range(len(station_defs))]
    stations: List[QueueStationLP] = []
    for i, (_, params) in enumerate(station_defs):
        routing: Dict[Optional[int], float] = {}
        for j, p_ij in enumerate(P[i]):
            if p_ij > 0.0:
                routing[station_ids[j]] = p_ij
        st = sim.create_lp(
            lp_id=station_ids[i],
            model_name=f"st_{i}",
            window=(warmup, horizon),
            seed=seed + 10 + i,
            downstream=sink_id,
            reject_to=sink_id,
            routing=routing,
            **params,
        )
        stations.append(st)

    sources: List[NetworkSourceLP] = []
    for i, g_i in enumerate(gamma):
        if g_i > 0.0:
            src = sim.create_lp(
                lp_id=1 + i,
                model_name="source",
                entry_station_id=station_ids[i],
                sink_id=sink_id,
                arrival_rate=g_i,
                horizon=horizon,
                window=(warmup, horizon),
                seed=seed + i,
            )
            sources.append(src)

    sim_stats = sim.run()
    station_summaries = [st.summary() for st in stations]
    sink_summary = sink.summary()
    total_generated = sum(src.generated for src in sources)
    total_rejected = sum(s["total_rejected"] for s in station_summaries)
    total_in_end = sum(s["in_system_end"] for s in station_summaries)
    total_cancelled = sum(s["cancelled"] for s in station_summaries)

    return {
        "sim_stats": sim_stats,
        "stations": station_summaries,
        "sink": sink_summary,
        "total_generated": total_generated,
        "total_rejected": total_rejected,
        "total_in_end": total_in_end,
        "total_cancelled": total_cancelled,
        "E_N_net": sum(s["E_n"] for s in station_summaries),
    }


class QueueNetworkUnitTests(unittest.TestCase):
    def test_open_tandem_burke(self) -> None:
        """Tandem M/M/1 -> M/M/2 -> M/M/inf matches Burke/Jackson theory."""
        station_defs = [
            (MM1Station, {"name": "S1_MM1", "mean_service": 1.0}),
            (MMcStation, {"name": "S2_MM2", "servers": 2, "mean_service": 1.5}),
            (MMInfStation, {"name": "S3_MMInf", "mean_service": 2.0}),
        ]
        gamma = [0.6, 0.0, 0.0]
        P = [
            [0.0, 1.0, 0.0],
            [0.0, 0.0, 1.0],
            [0.0, 0.0, 0.0],
        ]
        specs = [
            StationSpec("S1", 1, 1.0),
            StationSpec("S2", 2, 1.5),
            StationSpec("S3", INF, 2.0),
        ]
        theory = solve_open_jackson(specs, gamma, P)
        res = _run_open_network(station_defs, gamma, P, expected_ext_arrivals=8000, seed=2026)

        # Global conservation
        self.assertEqual(
            res["total_generated"],
            res["sink"]["completed"] + res["total_rejected"] + res["total_in_end"],
        )
        self.assertEqual(res["total_rejected"], 0)
        for i in range(3):
            self.assertAlmostEqual(res["stations"][i]["U"], theory["stations"][i]["U"], delta=0.08)
            self.assertAlmostEqual(res["stations"][i]["E_r"], theory["stations"][i]["E_r"], delta=0.35)
        self.assertAlmostEqual(res["sink"]["E_R_net"], theory["E_R_net"], delta=0.45)
        self.assertAlmostEqual(res["sink"]["E_hops"], 3.0, delta=1e-9)

    def test_open_dag_split_merge(self) -> None:
        """Feedforward DAG (split 0.6/0.4 -> merge) matches Jackson theory."""
        station_defs = [
            (MM1Station, {"name": "Entry", "mean_service": 0.5}),
            (MM1Station, {"name": "BranchA", "mean_service": 1.0}),
            (MMcStation, {"name": "BranchB", "servers": 2, "mean_service": 2.0}),
            (MM1Station, {"name": "Merge", "mean_service": 0.6}),
        ]
        gamma = [1.0, 0.0, 0.0, 0.0]
        P = [
            [0.0, 0.6, 0.4, 0.0],
            [0.0, 0.0, 0.0, 1.0],
            [0.0, 0.0, 0.0, 1.0],
            [0.0, 0.0, 0.0, 0.0],
        ]
        specs = [
            StationSpec("Entry", 1, 0.5),
            StationSpec("BranchA", 1, 1.0),
            StationSpec("BranchB", 2, 2.0),
            StationSpec("Merge", 1, 0.6),
        ]
        theory = solve_open_jackson(specs, gamma, P)
        res = _run_open_network(station_defs, gamma, P, expected_ext_arrivals=8000, seed=2027)

        self.assertEqual(
            res["total_generated"],
            res["sink"]["completed"] + res["total_rejected"] + res["total_in_end"],
        )
        for i in range(4):
            self.assertAlmostEqual(res["stations"][i]["lam"], theory["stations"][i]["lam"], delta=0.05)
            self.assertAlmostEqual(res["stations"][i]["U"], theory["stations"][i]["U"], delta=0.05)
        self.assertAlmostEqual(res["sink"]["E_R_net"], theory["E_R_net"], delta=0.5)

    def test_open_self_feedback(self) -> None:
        """Single M/M/1 with self-feedback p_11=0.4 (non-Poisson internal arrivals)."""
        station_defs = [(MM1Station, {"name": "SelfFB", "mean_service": 0.6})]
        gamma = [0.6]
        P = [[0.4]]  # lambda = 0.6 / (1 - 0.4) = 1.0, rho = 0.6
        specs = [StationSpec("SelfFB", 1, 0.6)]
        theory = solve_open_jackson(specs, gamma, P)
        res = _run_open_network(station_defs, gamma, P, expected_ext_arrivals=8000, seed=2028)

        self.assertEqual(
            res["total_generated"],
            res["sink"]["completed"] + res["total_rejected"] + res["total_in_end"],
        )
        self.assertAlmostEqual(res["stations"][0]["lam"], theory["stations"][0]["lam"], delta=0.06)
        self.assertAlmostEqual(res["stations"][0]["U"], theory["stations"][0]["U"], delta=0.05)
        self.assertAlmostEqual(res["sink"]["E_R_net"], theory["E_R_net"], delta=0.35)
        self.assertAlmostEqual(res["sink"]["E_hops"], theory["E_hops"], delta=0.08)

    def test_open_cycle_feedback(self) -> None:
        """3-station Open Jackson Network with cycle 1->2->3->1 and 2 external sources."""
        station_defs = [
            (MM1Station, {"name": "S1", "mean_service": 0.5}),
            (MMcStation, {"name": "S2", "servers": 2, "mean_service": 1.0}),
            (MM1Station, {"name": "S3", "mean_service": 0.6}),
        ]
        gamma = [0.5, 0.3, 0.0]
        P = [
            [0.0, 1.0, 0.0],
            [0.0, 0.0, 0.8],  # 0.2 exits directly from S2
            [0.3, 0.0, 0.0],  # 0.3 feeds back to S1, 0.7 exits from S3
        ]
        specs = [
            StationSpec("S1", 1, 0.5),
            StationSpec("S2", 2, 1.0),
            StationSpec("S3", 1, 0.6),
        ]
        theory = solve_open_jackson(specs, gamma, P)
        res = _run_open_network(station_defs, gamma, P, expected_ext_arrivals=8000, seed=2029)

        self.assertEqual(
            res["total_generated"],
            res["sink"]["completed"] + res["total_rejected"] + res["total_in_end"],
        )
        for i in range(3):
            self.assertAlmostEqual(res["stations"][i]["U"], theory["stations"][i]["U"], delta=0.05)
        self.assertAlmostEqual(res["E_N_net"], theory["E_N_net"], delta=0.45)
        self.assertAlmostEqual(res["sink"]["E_R_net"], theory["E_R_net"], delta=0.55)

    def test_non_jackson_finite_tandem_ctmc(self) -> None:
        """Non-Jackson M/M/1/3 -> M/M/1/3 loss tandem matches exact 16-state CTMC."""
        lam, mu1, K1, mu2, K2 = 1.2, 1.0, 3, 1.0, 3
        station_defs = [
            (MM1KStation, {"name": "S1_MM1K", "capacity": K1, "mean_service": 1.0 / mu1}),
            (MM1KStation, {"name": "S2_MM1K", "capacity": K2, "mean_service": 1.0 / mu2}),
        ]
        gamma = [lam, 0.0]
        P = [
            [0.0, 1.0],
            [0.0, 0.0],
        ]
        theory = solve_finite_tandem_ctmc(lam, mu1, K1, mu2, K2, p_fb=0.0)
        res = _run_open_network(station_defs, gamma, P, expected_ext_arrivals=10000, seed=2030)

        self.assertEqual(
            res["total_generated"],
            res["sink"]["completed"] + res["total_rejected"] + res["total_in_end"],
        )
        self.assertEqual(res["total_rejected"], res["sink"]["rejected"])
        for i in range(2):
            self.assertAlmostEqual(res["stations"][i]["U"], theory["stations"][i]["U"], delta=0.04)
            self.assertAlmostEqual(res["stations"][i]["p_B"], theory["stations"][i]["p_B"], delta=0.04)
            self.assertAlmostEqual(res["stations"][i]["E_n"], theory["stations"][i]["E_n"], delta=0.12)
        self.assertAlmostEqual(res["sink"]["X_net"], theory["X_net"], delta=0.05)

    def test_closed_central_server_mva(self) -> None:
        """Closed Central Server Network (CPU + Disk1 + Disk2 + Think) matches MVA."""
        N = 6
        horizon = 6000.0
        warmup = 600.0
        end_time = horizon
        bucket_width = max(end_time / 1000.0, 1e-3)

        P = [
            [0.0, 0.5, 0.3, 0.2],  # CPU -> Disk1 (0.5), Disk2 (0.3), Think (0.2)
            [1.0, 0.0, 0.0, 0.0],  # Disk1 -> CPU
            [1.0, 0.0, 0.0, 0.0],  # Disk2 -> CPU
            [1.0, 0.0, 0.0, 0.0],  # Think -> CPU
        ]
        specs = [
            StationSpec("CPU", 1, 0.2),
            StationSpec("Disk1", 1, 0.4),
            StationSpec("Disk2", 1, 0.5),
            StationSpec("Think", INF, 2.0),
        ]
        theory = solve_closed_mva(specs, P, N=N, ref_idx=0)

        sim = Simulation(
            SimulationOptions(
                end_time=end_time,
                dispatcher="sequential",
                bucket_width=bucket_width,
            ),
            models={
                "seeder": ClosedNetworkSeederLP,
                "mm1": MM1Station,
                "mminf": MMInfStation,
            },
        )
        ids = [10, 11, 12, 13]
        routing_dicts = [
            {ids[j]: P[i][j] for j in range(4) if P[i][j] > 0.0}
            for i in range(4)
        ]
        cpu = sim.create_lp(lp_id=ids[0], model_name="mm1", name="CPU",
                            mean_service=0.2, window=(warmup, horizon), seed=3001, routing=routing_dicts[0])
        d1 = sim.create_lp(lp_id=ids[1], model_name="mm1", name="Disk1",
                           mean_service=0.4, window=(warmup, horizon), seed=3002, routing=routing_dicts[1])
        d2 = sim.create_lp(lp_id=ids[2], model_name="mm1", name="Disk2",
                           mean_service=0.5, window=(warmup, horizon), seed=3003, routing=routing_dicts[2])
        think = sim.create_lp(lp_id=ids[3], model_name="mminf", name="Think",
                              mean_service=2.0, window=(warmup, horizon), seed=3004, routing=routing_dicts[3])
        sim.create_lp(lp_id=1, model_name="seeder", initial_jobs={ids[0]: N})

        sim.run()
        stations = [cpu, d1, d2, think]
        summaries = [st.summary() for st in stations]

        # Exact population conservation at end of simulation
        self.assertEqual(sum(s["in_system_end"] for s in summaries), N)
        # Sum of E[n_i] == N
        self.assertAlmostEqual(sum(s["E_n"] for s in summaries), float(N), delta=1e-6)
        for i in range(4):
            self.assertAlmostEqual(summaries[i]["U"], theory["stations"][i]["U"], delta=0.12)
            self.assertAlmostEqual(summaries[i]["E_n"], theory["stations"][i]["E_n"], delta=0.25)

    def test_network_constraints_validation(self) -> None:
        """Constraint validator rejects invalid routing, absorbing failures, and instability."""
        # Routing sum > 1
        with self.assertRaises(ValueError):
            validate_network_constraints([[0.6, 0.5], [0.0, 0.0]], gamma=[1.0, 0.0])

        # Negative probability
        with self.assertRaises(ValueError):
            validate_network_constraints([[-0.1, 0.5], [0.0, 0.0]], gamma=[1.0, 0.0])

        # Open network with no exit path (rho(P) == 1)
        with self.assertRaises(ValueError):
            validate_network_constraints([[0.0, 1.0], [1.0, 0.0]], gamma=[1.0, 0.0])

        # Unstable station (lambda >= c * mu)
        with self.assertRaises(ValueError):
            validate_network_constraints(
                [[0.5]],
                gamma=[0.6],
                servers=[1],
                capacities=[INF],
                service_rates=[1.0],  # lambda = 1.2 >= 1.0
            )

        # Closed network with K < N
        with self.assertRaises(ValueError):
            validate_network_constraints(
                [[0.0, 1.0], [1.0, 0.0]],
                capacities=[3, INF],
                is_closed=True,
                total_jobs=5,
            )

        # LadderQueue wrap-around risk
        with self.assertRaises(ValueError):
            validate_network_constraints(
                [[0.0]],
                gamma=[0.5],
                end_time=2000.0,
                bucket_width=1.0,  # 2000 >= 1024
            )


if __name__ == "__main__":
    unittest.main(verbosity=2)
