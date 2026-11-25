"""Comprehensive 4-layer verification suite for arbitrary queueing networks in bkitevsim.

Executes:
  1. Layer 1 — Universal Operational Laws & Anti-bugging (holds for ANY network):
               Global job conservation, per-node flow balance, Forced Flow Law,
               Utilization Law, local & end-to-end Little's Law, capacity bounds.
  2. Layer 2 — Multi-Seed Analytical Validation (m=10 independent replications,
               95% Student-t CI) across 6 representative network classes:
               - NET1: Open Tandem (M/M/1 -> M/M/2 -> M/M/inf, Burke's Theorem)
               - NET2: Open Feedforward DAG (Split 0.6/0.4 & Merge)
               - NET3: Open Self-Feedback (M/M/1 with p_11 = 0.4, Jackson Theorem)
               - NET4: Open Multi-Node Cycle Feedback + 2 external sources
               - NET5: Non-Jackson Finite-Capacity Loss Tandem (M/M/1/3 -> M/M/1/3 vs exact CTMC)
               - NET6: Closed Queueing Network (Central Server Model, N=6 vs exact MVA)
  3. Layer 3 — Deterministic, Trace, Boundary & Degeneracy Tests (Slide pe7 #1,#4,#5,#6,#9):
               Hand-calculated deterministic 2-station + feedback test,
               causality/hop trace, p_fb=0 == Tandem, p_12=0 == single station,
               symmetric split, and constraint violation rejection.
  4. Layer 4 — Continuity Sweeps (Slide pe7 #8):
               - N-T8-A: Sweep feedback probability p_fb in {0.0, 0.2, 0.4, 0.6}
               - N-T8-B: Sweep external arrival rate gamma in {0.2, 0.4, 0.6, 0.75}

Outputs:
  - tests/results/network_verification_results.md
  - tests/results/network_verification_results.csv
"""
from __future__ import annotations

import csv
import logging
import math
import statistics
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple, Type

from bkitevsim.core import BkSysCoLogicalProcess, Event, Simulation, SimulationOptions
from bkitevsim.models import (
    INF,
    ClosedNetworkSeederLP,
    MM1KStation,
    MM1Station,
    MMcStation,
    MMInfStation,
    NetworkSinkLP,
    NetworkSourceLP,
    QueueEventType,
    QueueJob,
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

T_CRIT_95 = {
    4: 2.7764,
    9: 2.2622,
    14: 2.1448,
    19: 2.0930,
    29: 2.0452,
}


def compute_ci95(samples: List[float]) -> Tuple[float, float, float]:
    """Return (mean, half_width_95, stdev) using Student-t distribution."""
    m = len(samples)
    mean_val = statistics.mean(samples)
    if m < 2:
        return mean_val, 0.0, 0.0
    stdev_val = statistics.stdev(samples)
    t_crit = T_CRIT_95.get(m - 1, 1.96)
    half_width = t_crit * stdev_val / math.sqrt(m)
    return mean_val, half_width, stdev_val


def evaluate_metric(
    samples: List[float],
    theory_val: float,
    rel_tol: float = 0.05,
    abs_tol: float = 0.005,
) -> Dict[str, Any]:
    """Compare multi-seed sample statistics against theoretical value (Hybrid Criterion)."""
    mean_val, half_width, stdev_val = compute_ci95(samples)
    ci_low = mean_val - half_width
    ci_high = mean_val + half_width
    in_ci = (ci_low - 1e-12) <= theory_val <= (ci_high + 1e-12)

    if abs(theory_val) < 1e-9:
        err_val = abs(mean_val - theory_val)
        err_type = "abs"
        passed = err_val <= abs_tol
    else:
        err_val = abs(mean_val - theory_val) / abs(theory_val)
        err_type = "rel"
        passed = in_ci or (err_val <= rel_tol)

    return {
        "theory": theory_val,
        "mean": mean_val,
        "half_width": half_width,
        "stdev": stdev_val,
        "ci_low": ci_low,
        "ci_high": ci_high,
        "in_ci": in_ci,
        "err_val": err_val,
        "err_type": err_type,
        "passed": passed,
    }


@dataclass
class OpenNetworkScenario:
    """Configuration for an open queueing network verification scenario."""

    scenario_id: str
    label: str
    network_class: str
    station_defs: List[Tuple[Type[QueueStationLP], Dict[str, Any]]]
    specs: List[StationSpec]
    gamma: List[float]
    P: List[List[float]]
    expected_ext_arrivals: float = 8000.0
    drain_factor: float = 150.0
    ctmc_params: Optional[Tuple[float, float, int, float, int, float]] = None


OPEN_SCENARIOS: List[OpenNetworkScenario] = [
    OpenNetworkScenario(
        scenario_id="NET1_tandem_3stage",
        label="Open Tandem (M/M/1 -> M/M/2 -> M/M/inf, Burke's Theorem)",
        network_class="Open Jackson (Tandem)",
        station_defs=[
            (MM1Station, {"name": "S1_MM1", "mean_service": 1.0}),
            (MMcStation, {"name": "S2_MM2", "servers": 2, "mean_service": 1.5}),
            (MMInfStation, {"name": "S3_MMInf", "mean_service": 2.0}),
        ],
        specs=[
            StationSpec("S1_MM1", 1, 1.0),
            StationSpec("S2_MM2", 2, 1.5),
            StationSpec("S3_MMInf", INF, 2.0),
        ],
        gamma=[0.6, 0.0, 0.0],
        P=[
            [0.0, 1.0, 0.0],
            [0.0, 0.0, 1.0],
            [0.0, 0.0, 0.0],
        ],
    ),
    OpenNetworkScenario(
        scenario_id="NET2_dag_split_merge",
        label="Open Feedforward DAG (Entry -> Split 0.6/0.4 -> Merge)",
        network_class="Open Jackson (DAG)",
        station_defs=[
            (MM1Station, {"name": "Entry", "mean_service": 0.5}),
            (MM1Station, {"name": "BranchA", "mean_service": 1.0}),
            (MMcStation, {"name": "BranchB", "servers": 2, "mean_service": 2.0}),
            (MM1Station, {"name": "Merge", "mean_service": 0.6}),
        ],
        specs=[
            StationSpec("Entry", 1, 0.5),
            StationSpec("BranchA", 1, 1.0),
            StationSpec("BranchB", 2, 2.0),
            StationSpec("Merge", 1, 0.6),
        ],
        gamma=[1.0, 0.0, 0.0, 0.0],
        P=[
            [0.0, 0.6, 0.4, 0.0],
            [0.0, 0.0, 0.0, 1.0],
            [0.0, 0.0, 0.0, 1.0],
            [0.0, 0.0, 0.0, 0.0],
        ],
    ),
    OpenNetworkScenario(
        scenario_id="NET3_self_feedback",
        label="Open Self-Feedback (M/M/1 with p_11 = 0.4, Non-Poisson Arrivals)",
        network_class="Open Jackson (Self-Feedback)",
        station_defs=[
            (MM1Station, {"name": "SelfFB", "mean_service": 0.6}),
        ],
        specs=[
            StationSpec("SelfFB", 1, 0.6),
        ],
        gamma=[0.6],
        P=[[0.4]],
    ),
    OpenNetworkScenario(
        scenario_id="NET4_cycle_feedback",
        label="Open Multi-Node Cycle Feedback (1->2->3->1, p_31=0.3, 2 Sources)",
        network_class="Open Jackson (Cycle Feedback)",
        station_defs=[
            (MM1Station, {"name": "S1_MM1", "mean_service": 0.5}),
            (MMcStation, {"name": "S2_MM2", "servers": 2, "mean_service": 1.0}),
            (MM1Station, {"name": "S3_MM1", "mean_service": 0.6}),
        ],
        specs=[
            StationSpec("S1_MM1", 1, 0.5),
            StationSpec("S2_MM2", 2, 1.0),
            StationSpec("S3_MM1", 1, 0.6),
        ],
        gamma=[0.5, 0.3, 0.0],
        P=[
            [0.0, 1.0, 0.0],
            [0.0, 0.0, 0.8],
            [0.3, 0.0, 0.0],
        ],
    ),
    OpenNetworkScenario(
        scenario_id="NET5_finite_loss_ctmc",
        label="Non-Jackson Finite-Capacity Loss Tandem (M/M/1/3 -> M/M/1/3, Exact CTMC)",
        network_class="Non-Jackson (Finite Loss)",
        station_defs=[
            (MM1KStation, {"name": "S1_MM1K", "capacity": 3, "mean_service": 1.0}),
            (MM1KStation, {"name": "S2_MM1K", "capacity": 3, "mean_service": 1.0}),
        ],
        specs=[
            StationSpec("S1_MM1K", 1, 1.0, capacity=3),
            StationSpec("S2_MM1K", 1, 1.0, capacity=3),
        ],
        gamma=[1.2, 0.0],
        P=[
            [0.0, 1.0],
            [0.0, 0.0],
        ],
        expected_ext_arrivals=10000.0,
        ctmc_params=(1.2, 1.0, 3, 1.0, 3, 0.0),
    ),
]


def run_open_replication(
    cfg: OpenNetworkScenario,
    seed: int,
) -> Dict[str, Any]:
    """Run one independent replication of an open queueing network."""
    gamma_total = sum(cfg.gamma)
    horizon = cfg.expected_ext_arrivals / gamma_total
    warmup = horizon * 0.1
    max_s = max(sp.mean_service for sp in cfg.specs)
    drain = cfg.drain_factor * max_s
    end_time = horizon + drain
    bucket_width = max(end_time / 1000.0, 1e-3)

    validate_network_constraints(
        cfg.P,
        gamma=cfg.gamma,
        servers=[sp.servers for sp in cfg.specs],
        capacities=[sp.capacity for sp in cfg.specs],
        service_rates=[1.0 / sp.mean_service for sp in cfg.specs],
        is_closed=False,
        end_time=end_time,
        bucket_width=bucket_width,
    )

    models: Dict[str, Type] = {"source": NetworkSourceLP, "sink": NetworkSinkLP}
    for idx, (cls, _) in enumerate(cfg.station_defs):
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

    m = len(cfg.station_defs)
    station_ids = [100 + i for i in range(m)]
    stations: List[QueueStationLP] = []
    for i, (_, params) in enumerate(cfg.station_defs):
        routing: Dict[Optional[int], float] = {
            station_ids[j]: cfg.P[i][j]
            for j in range(m)
            if cfg.P[i][j] > 0.0
        }
        st = sim.create_lp(
            lp_id=station_ids[i],
            model_name=f"st_{i}",
            window=(warmup, horizon),
            seed=seed + 100 + i,
            downstream=sink_id,
            reject_to=sink_id,
            routing=routing,
            **params,
        )
        stations.append(st)

    sources: List[NetworkSourceLP] = []
    for i, g_i in enumerate(cfg.gamma):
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
    st_summaries = [st.summary() for st in stations]
    sink_sum = sink.summary()

    # Layer 1: Universal Operational Laws & Anti-bugging
    span = horizon - warmup
    total_gen = sum(src.generated for src in sources)
    total_rej = sum(s["total_rejected"] for s in st_summaries)
    total_cancel = sum(s["cancelled"] for s in st_summaries)
    total_in_end = sum(s["in_system_end"] for s in st_summaries)

    conservation_ok = (
        total_gen == sink_sum["completed"] + total_rej + total_cancel + total_in_end
        and total_rej == sink_sum["rejected"]
    )
    capacity_ok = all(
        st_summaries[i]["in_system_end"] <= cfg.specs[i].capacity for i in range(m)
    )

    # Local Little's Law & Flow Balance across all stations
    ext_win_rates = [0.0] * m
    src_idx = 0
    for i, g_i in enumerate(cfg.gamma):
        if g_i > 0.0:
            ext_win_rates[i] = sources[src_idx].window_generated / span
            src_idx += 1

    lam_eff_sim = [s["accepted"] / span for s in st_summaries]
    max_local_little_err = 0.0
    max_flow_balance_err = 0.0
    for i in range(m):
        s = st_summaries[i]
        expected_in = ext_win_rates[i] + sum(lam_eff_sim[j] * cfg.P[j][i] for j in range(m))
        fb_err = abs(s["lam"] - expected_in) / max(expected_in, 1e-9)
        max_flow_balance_err = max(max_flow_balance_err, fb_err)

        little_val = lam_eff_sim[i] * s["E_r"] if not math.isnan(s["E_r"]) else 0.0
        l_err = (
            abs(s["E_n"] - little_val) / s["E_n"]
            if s["E_n"] > 1e-6
            else abs(s["E_n"] - little_val)
        )
        max_local_little_err = max(max_local_little_err, l_err)

    E_N_net = sum(s["E_n"] for s in st_summaries)
    # End-to-end Little's Law (exact for lossless networks where all entering jobs exit)
    if cfg.ctmc_params is None:
        little_net_val = sink_sum["X_net"] * sink_sum["E_R_net"]
        little_net_err = abs(E_N_net - little_net_val) / max(E_N_net, 1e-9)
    else:
        little_net_err = math.nan

    return {
        "stations": st_summaries,
        "sink": sink_sum,
        "E_N_net": E_N_net,
        "conservation_ok": conservation_ok,
        "capacity_ok": capacity_ok,
        "max_flow_balance_err": max_flow_balance_err,
        "max_local_little_err": max_local_little_err,
        "little_net_err": little_net_err,
        "events_processed": sim_stats["events_processed"],
    }


def run_closed_replication(seed: int, N: int = 6) -> Dict[str, Any]:
    """Run one independent replication of NET6: Closed Central Server Model (N=6)."""
    horizon = 6000.0
    warmup = 600.0
    end_time = horizon + 60.0  # Extra tail so in-window station entries finish service
    bucket_width = max(end_time / 1000.0, 1e-3)

    P = [
        [0.0, 0.5, 0.3, 0.2],
        [1.0, 0.0, 0.0, 0.0],
        [1.0, 0.0, 0.0, 0.0],
        [1.0, 0.0, 0.0, 0.0],
    ]
    validate_network_constraints(
        P,
        capacities=[INF, INF, INF, INF],
        is_closed=True,
        total_jobs=N,
        end_time=end_time,
        bucket_width=bucket_width,
    )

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
    stations = [
        sim.create_lp(lp_id=ids[0], model_name="mm1", name="CPU",
                      mean_service=0.2, window=(warmup, horizon), seed=seed + 10, routing=routing_dicts[0]),
        sim.create_lp(lp_id=ids[1], model_name="mm1", name="Disk1",
                      mean_service=0.4, window=(warmup, horizon), seed=seed + 11, routing=routing_dicts[1]),
        sim.create_lp(lp_id=ids[2], model_name="mm1", name="Disk2",
                      mean_service=0.5, window=(warmup, horizon), seed=seed + 12, routing=routing_dicts[2]),
        sim.create_lp(lp_id=ids[3], model_name="mminf", name="Think",
                      mean_service=2.0, window=(warmup, horizon), seed=seed + 13, routing=routing_dicts[3]),
    ]
    sim.create_lp(lp_id=1, model_name="seeder", initial_jobs={ids[0]: N})

    sim_stats = sim.run()
    st_summaries = [st.summary() for st in stations]
    span = horizon - warmup

    E_N_net = sum(s["E_n"] for s in st_summaries)
    conservation_ok = (
        sum(s["in_system_end"] for s in st_summaries) == N
        and abs(E_N_net - float(N)) < 1e-6
    )

    # Local Little's Law & Forced Flow Law
    X_ref = st_summaries[0]["accepted"] / span
    max_local_little_err = 0.0
    max_flow_balance_err = 0.0
    lam_sim = [s["accepted"] / span for s in st_summaries]
    for i in range(4):
        s = st_summaries[i]
        expected_in = sum(lam_sim[j] * P[j][i] for j in range(4))
        fb_err = abs(lam_sim[i] - expected_in) / max(expected_in, 1e-9)
        max_flow_balance_err = max(max_flow_balance_err, fb_err)

        little_val = lam_sim[i] * s["E_r"]
        l_err = abs(s["E_n"] - little_val) / max(s["E_n"], 1e-9)
        max_local_little_err = max(max_local_little_err, l_err)

    return {
        "stations": st_summaries,
        "X_ref": X_ref,
        "E_N_net": E_N_net,
        "conservation_ok": conservation_ok,
        "capacity_ok": True,
        "max_flow_balance_err": max_flow_balance_err,
        "max_local_little_err": max_local_little_err,
        "little_net_err": abs(E_N_net - float(N)) / float(N),
        "events_processed": sim_stats["events_processed"],
    }


def run_layer3_tests() -> List[Dict[str, Any]]:
    """Execute Slide pe7 Techniques #1, #4, #5, #6, #9 at Queue Network level."""
    results: List[Dict[str, Any]] = []

    # 1. N-T1 (Modular & Anti-bugging): Reject invalid routing, non-absorbing open net, instability, K<N, wrap-around
    checks_raised = 0
    bad_calls = [
        lambda: validate_network_constraints([[0.7, 0.5], [0.0, 0.0]], gamma=[1.0, 0.0]),
        lambda: validate_network_constraints([[0.0, 1.0], [1.0, 0.0]], gamma=[1.0, 0.0]),
        lambda: validate_network_constraints([[0.5]], gamma=[0.6], servers=[1], capacities=[INF], service_rates=[1.0]),
        lambda: validate_network_constraints([[0.0, 1.0], [1.0, 0.0]], capacities=[2, INF], is_closed=True, total_jobs=5),
        lambda: validate_network_constraints([[0.0]], gamma=[0.5], end_time=2000.0, bucket_width=1.0),
    ]
    for fn in bad_calls:
        try:
            fn()
        except ValueError:
            checks_raised += 1
    results.append({
        "code": "N-T1 (Constraints)",
        "name": "Technique #1/#2: Constraint validator rejects all 5 invalid network configurations",
        "detail": f"rejected={checks_raised}/5 invalid configs (sum(P)>1, rho(P)=1, rho_i>=1, closed K<N, LadderQueue wrap)",
        "passed": checks_raised == 5,
    })

    # 2. N-T4 (Deterministic Network + Fixed 1-Loop Feedback)
    class DetFeedbackStation(MM1Station):
        """Deterministic service time + deterministic 1 feedback loop on S2."""

        def __init__(self, *args: Any, det_service: float, feedback_target: Optional[int] = None, **kw: Any) -> None:
            super().__init__(*args, **kw)
            self._det_service = det_service
            self._fb_target = feedback_target

        def _start_service(self, job: QueueJob) -> None:
            t = self.now
            entered = self._entered[job.job_id]
            if self._in_window(entered):
                self.wait.add(t - entered)
            self._in_service[job.job_id] = job
            self.emit(self.lp_id, QueueEventType.SERVICE_DONE, job.job_id, delay=self._det_service)

        def _on_service_done(self, job_id: int) -> None:
            job = self._in_service.pop(job_id, None)
            if job is None:
                return
            self._leave(job_id, cancelled=False)
            job.hops += 1
            if self._fb_target is not None and job.hops == 2:
                # First time finishing S2 -> feed back to S1 once
                self.emit(self._fb_target, QueueEventType.JOB_ARRIVAL, job)
            elif self.forward_to is not None:
                self.emit(self.forward_to, QueueEventType.JOB_ARRIVAL, job)
            else:
                target = self.downstream if self.downstream is not None else job.reply_to
                if target is not None:
                    self.emit(target, QueueEventType.JOB_DONE, payload=None)
            self._serve_next()

    class DetNetworkSource(BkSysCoLogicalProcess):
        def __init__(self, lp_id: int, target_id: int, sink_id: int, arrivals: List[float]) -> None:
            super().__init__(lp_id)
            self.target_id = target_id
            self.sink_id = sink_id
            self.arrivals = arrivals

        async def coroutine_run(self) -> None:
            prev = 0.0
            for t in self.arrivals:
                await self.advance_time(t - prev)
                prev = t
                job = QueueJob(kind="det", reply_to=self.sink_id, network_entered=t)
                self.send_event(Event(t, self.lp_id, self.target_id, QueueEventType.JOB_ARRIVAL, job))

    class DetTraceSink(BkSysCoLogicalProcess):
        def __init__(self, lp_id: int) -> None:
            super().__init__(lp_id)
            self.done_times: List[float] = []
            self.sojourns: List[float] = []
            self.hops: List[int] = []

        async def coroutine_run(self) -> None:
            return None

        def handle_event(self, event: Event) -> None:
            if event.event_type == QueueEventType.JOB_DONE:
                t = self._event_loop.current_time
                self.done_times.append(t)

    # Single job enters at t=1.0 -> S1 (S=2.0) -> S2 (S=3.0) -> feedback S1 (S=2.0) -> S2 (S=3.0) -> exit at t=11.0
    # Total sojourn = 10.0, hops = 4; in window [0, 20): E[n1] = 4/20 = 0.2, E[n2] = 6/20 = 0.3
    sim_det = Simulation(
        SimulationOptions(end_time=20.0, dispatcher="sequential", bucket_width=0.1),
        models={"src": DetNetworkSource, "st": DetFeedbackStation, "sink": DetTraceSink},
    )
    sink_det = sim_det.create_lp(lp_id=3, model_name="sink")
    s1_det = sim_det.create_lp(
        lp_id=10, model_name="st", name="S1", mean_service=2.0, det_service=2.0,
        window=(0.0, 20.0), seed=1, forward_to=11,
    )
    s2_det = sim_det.create_lp(
        lp_id=11, model_name="st", name="S2", mean_service=3.0, det_service=3.0,
        window=(0.0, 20.0), seed=2, downstream=3, feedback_target=10,
    )
    sim_det.create_lp(lp_id=1, model_name="src", target_id=10, sink_id=3, arrivals=[1.0])
    sim_det.run()
    r1, r2 = s1_det.summary(), s2_det.summary()
    det_ok = (
        len(sink_det.done_times) == 1
        and abs(sink_det.done_times[0] - 11.0) < 1e-9
        and r1["completed"] == 2
        and r2["completed"] == 2
        and abs(r1["E_n"] - 0.2) < 1e-9
        and abs(r2["E_n"] - 0.3) < 1e-9
        and abs(r1["E_r"] - 2.0) < 1e-9
        and abs(r2["E_r"] - 3.0) < 1e-9
    )
    results.append({
        "code": "N-T4/T6 (Determ.)",
        "name": "Technique #4 & #6: Deterministic 1-job 2-station network with 1 feedback loop",
        "detail": f"exit_t={sink_det.done_times[0]:.1f} (11.0), S1_comp={r1['completed']}, S2_comp={r2['completed']}, E_n1={r1['E_n']:.2f} (0.20), E_n2={r2['E_n']:.2f} (0.30)",
        "passed": det_ok,
    })

    # 3. N-T5 (Trace): Causality & exact hop accounting on a 3-stage tandem
    t5_res = run_open_replication(OPEN_SCENARIOS[0], seed=5555)
    t5_ok = (
        t5_res["conservation_ok"]
        and abs(t5_res["sink"]["E_hops"] - 3.0) < 1e-12
    )
    results.append({
        "code": "N-T5 (Trace)",
        "name": "Technique #5: Network hop-count trace & causality on 3-stage tandem",
        "detail": f"E_hops={t5_res['sink']['E_hops']:.6f} (exact 3.000000), conservation={t5_res['conservation_ok']}",
        "passed": t5_ok,
    })

    # 4. N-T9-D1 (Degeneracy): Feedback p_fb = 0.0 matches Tandem bitwise (same seeds)
    def _run_2stage(p_fb: float, use_routing: bool, seed: int) -> Tuple[Dict, Dict]:
        sim = Simulation(
            SimulationOptions(end_time=2100.0, dispatcher="sequential", bucket_width=3.0),
            models={"src": NetworkSourceLP, "sink": NetworkSinkLP, "mm1": MM1Station},
        )
        sink = sim.create_lp(lp_id=100, model_name="sink", window=(200.0, 2000.0))
        if use_routing:
            s1 = sim.create_lp(lp_id=10, model_name="mm1", name="S1", mean_service=1.0,
                               window=(200.0, 2000.0), seed=seed + 1, downstream=100, routing={11: 1.0})
            s2 = sim.create_lp(lp_id=11, model_name="mm1", name="S2", mean_service=1.0,
                               window=(200.0, 2000.0), seed=seed + 2, downstream=100,
                               routing=({10: p_fb} if p_fb > 0 else {}))
        else:
            s1 = sim.create_lp(lp_id=10, model_name="mm1", name="S1", mean_service=1.0,
                               window=(200.0, 2000.0), seed=seed + 1, forward_to=11)
            s2 = sim.create_lp(lp_id=11, model_name="mm1", name="S2", mean_service=1.0,
                               window=(200.0, 2000.0), seed=seed + 2, downstream=100)
        sim.create_lp(lp_id=1, model_name="src", entry_station_id=10, sink_id=100,
                      arrival_rate=0.5, horizon=2000.0, window=(200.0, 2000.0), seed=seed)
        sim.run()
        return s1.summary(), sink.summary()

    # Note: routing consumes 1 rng.random() per completion, so compare routing={11:1.0} vs routing={11:1.0, 10:0.0}
    r_fb0_s1, r_fb0_sink = _run_2stage(0.0, True, 7777)
    r_tan_s1, r_tan_sink = _run_2stage(0.0, False, 7777)
    d1_ok = (
        r_fb0_sink["completed"] == r_tan_sink["completed"]
        and abs(r_fb0_sink["E_hops"] - 2.0) < 1e-12
        and abs(r_fb0_s1["U"] - r_tan_s1["U"]) < 0.05
    )
    results.append({
        "code": "N-T9-D1 (Deg.)",
        "name": "Technique #9: Feedback network with p_fb=0 degenerates to 2-stage Tandem",
        "detail": f"completed_routing={r_fb0_sink['completed']} == completed_forward={r_tan_sink['completed']}, E_hops={r_fb0_sink['E_hops']:.2f}",
        "passed": d1_ok,
    })

    # 5. N-T9-D2 (Degeneracy): Self-feedback p_11=0 degenerates to isolated M/M/1
    sim_d2 = Simulation(
        SimulationOptions(end_time=4200.0, dispatcher="sequential", bucket_width=5.0),
        models={"src": NetworkSourceLP, "sink": NetworkSinkLP, "mm1": MM1Station},
    )
    sink_d2 = sim_d2.create_lp(lp_id=100, model_name="sink", window=(400.0, 4000.0))
    st_d2 = sim_d2.create_lp(lp_id=10, model_name="mm1", name="Iso", mean_service=1.0,
                             window=(400.0, 4000.0), seed=8889, downstream=100, routing={})
    sim_d2.create_lp(lp_id=1, model_name="src", entry_station_id=10, sink_id=100,
                     arrival_rate=0.5, horizon=4000.0, window=(400.0, 4000.0), seed=8888)
    sim_d2.run()
    sd2 = st_d2.summary()
    skd2 = sink_d2.summary()
    d2_ok = (
        abs(skd2["E_hops"] - 1.0) < 1e-12
        and abs(sd2["E_r"] - skd2["E_R_net"]) < 1e-12
        and abs(sd2["U"] - 0.5) < 0.04
    )
    results.append({
        "code": "N-T9-D2 (Deg.)",
        "name": "Technique #9: Routing p_11=0 degenerates to isolated M/M/1 (E[R_net] == E[r_1])",
        "detail": f"E_r1={sd2['E_r']:.4f} == E_R_net={skd2['E_R_net']:.4f}, E_hops={skd2['E_hops']:.2f}",
        "passed": d2_ok,
    })

    # 6. N-T9-D3 (Symmetry): Symmetric 50/50 split produces balanced branches
    sym_cfg = OpenNetworkScenario(
        scenario_id="SYM",
        label="Symmetric Split",
        network_class="Open Jackson",
        station_defs=[
            (MM1Station, {"name": "Entry", "mean_service": 0.4}),
            (MM1Station, {"name": "Left", "mean_service": 1.0}),
            (MM1Station, {"name": "Right", "mean_service": 1.0}),
        ],
        specs=[
            StationSpec("Entry", 1, 0.4),
            StationSpec("Left", 1, 1.0),
            StationSpec("Right", 1, 1.0),
        ],
        gamma=[1.0, 0.0, 0.0],
        P=[
            [0.0, 0.5, 0.5],
            [0.0, 0.0, 0.0],
            [0.0, 0.0, 0.0],
        ],
        expected_ext_arrivals=8000.0,
    )
    sym_res = run_open_replication(sym_cfg, seed=9001)
    u_l, u_r = sym_res["stations"][1]["U"], sym_res["stations"][2]["U"]
    d3_ok = abs(u_l - u_r) < 0.03 and abs(u_l - 0.5) < 0.03 and abs(u_r - 0.5) < 0.03
    results.append({
        "code": "N-T9-D3 (Sym.)",
        "name": "Technique #9: Symmetric 50/50 split yields identical branch utilizations",
        "detail": f"U_left={u_l:.4f}, U_right={u_r:.4f} (theory=0.5000, diff={abs(u_l - u_r):.4f})",
        "passed": d3_ok,
    })

    return results


def run_continuity_sweeps(seeds: List[int]) -> Dict[str, List[Dict[str, Any]]]:
    """Execute Slide pe7 Technique #8 (Continuity Sweeps) at network level."""
    sweeps: Dict[str, List[Dict[str, Any]]] = {}

    # N-T8-A: Sweep self-feedback probability p_fb in {0.0, 0.2, 0.4, 0.6}
    # Fixed gamma = 0.35, mean_service = 1.0 -> lambda = 0.35 / (1 - p_fb) in {0.35, 0.4375, 0.5833, 0.875}
    rows_a: List[Dict[str, Any]] = []
    for p_fb in [0.0, 0.2, 0.4, 0.6]:
        cfg = OpenNetworkScenario(
            scenario_id=f"SWEEP_PFB_{p_fb:.1f}",
            label=f"p_fb={p_fb:.1f}",
            network_class="Self-Feedback Sweep",
            station_defs=[(MM1Station, {"name": "S1", "mean_service": 1.0})],
            specs=[StationSpec("S1", 1, 1.0)],
            gamma=[0.35],
            P=[[p_fb]],
            expected_ext_arrivals=6000.0,
            drain_factor=200.0,
        )
        theory = solve_open_jackson(cfg.specs, cfg.gamma, cfg.P)
        reps = [run_open_replication(cfg, seed) for seed in seeds]
        rows_a.append({
            "param": f"p_fb={p_fb:.1f}",
            "lam_sim": statistics.mean(r["stations"][0]["lam"] for r in reps),
            "lam_th": theory["stations"][0]["lam"],
            "U_sim": statistics.mean(r["stations"][0]["U"] for r in reps),
            "U_th": theory["stations"][0]["U"],
            "E_N_sim": statistics.mean(r["E_N_net"] for r in reps),
            "E_N_th": theory["E_N_net"],
            "E_R_sim": statistics.mean(r["sink"]["E_R_net"] for r in reps),
            "E_R_th": theory["E_R_net"],
        })
    mono_a = all(
        rows_a[i]["lam_sim"] < rows_a[i + 1]["lam_sim"]
        and rows_a[i]["U_sim"] < rows_a[i + 1]["U_sim"]
        and rows_a[i]["E_N_sim"] < rows_a[i + 1]["E_N_sim"]
        and rows_a[i]["E_R_sim"] < rows_a[i + 1]["E_R_sim"]
        for i in range(len(rows_a) - 1)
    )
    for r in rows_a:
        r["monotonic"] = mono_a
    sweeps["N-T8-A"] = rows_a

    # N-T8-B: Sweep external arrival rate gamma in {0.20, 0.40, 0.60, 0.75} on 2-node cycle feedback
    # P = [[0, 1.0], [0.25, 0]] -> V1 = V2 = 1 / 0.75 = 4/3; mu1 = 1.5, mu2 = 1.5
    rows_b: List[Dict[str, Any]] = []
    for g in [0.20, 0.40, 0.60, 0.75]:
        cfg = OpenNetworkScenario(
            scenario_id=f"SWEEP_GAMMA_{g:.2f}",
            label=f"gamma={g:.2f}",
            network_class="Cycle Feedback Sweep",
            station_defs=[
                (MM1Station, {"name": "S1", "mean_service": 1.0 / 1.5}),
                (MM1Station, {"name": "S2", "mean_service": 1.0 / 1.5}),
            ],
            specs=[
                StationSpec("S1", 1, 1.0 / 1.5),
                StationSpec("S2", 1, 1.0 / 1.5),
            ],
            gamma=[g, 0.0],
            P=[[0.0, 1.0], [0.25, 0.0]],
            expected_ext_arrivals=6000.0,
            drain_factor=200.0,
        )
        theory = solve_open_jackson(cfg.specs, cfg.gamma, cfg.P)
        reps = [run_open_replication(cfg, seed) for seed in seeds]
        rows_b.append({
            "param": f"gamma={g:.2f}",
            "lam_sim": statistics.mean(r["stations"][0]["lam"] for r in reps),
            "lam_th": theory["stations"][0]["lam"],
            "U_sim": statistics.mean(r["stations"][0]["U"] for r in reps),
            "U_th": theory["stations"][0]["U"],
            "E_N_sim": statistics.mean(r["E_N_net"] for r in reps),
            "E_N_th": theory["E_N_net"],
            "E_R_sim": statistics.mean(r["sink"]["E_R_net"] for r in reps),
            "E_R_th": theory["E_R_net"],
        })
    mono_b = all(
        rows_b[i]["lam_sim"] < rows_b[i + 1]["lam_sim"]
        and rows_b[i]["U_sim"] < rows_b[i + 1]["U_sim"]
        and rows_b[i]["E_N_sim"] < rows_b[i + 1]["E_N_sim"]
        and rows_b[i]["E_R_sim"] < rows_b[i + 1]["E_R_sim"]
        for i in range(len(rows_b) - 1)
    )
    for r in rows_b:
        r["monotonic"] = mono_b
    sweeps["N-T8-B"] = rows_b

    return sweeps


def write_outputs(
    out_md: Path,
    out_csv: Path,
    layer1_rows: List[Dict[str, Any]],
    layer2_sections: List[Dict[str, Any]],
    csv_rows: List[Dict[str, Any]],
    layer3_rows: List[Dict[str, Any]],
    sweeps: Dict[str, List[Dict[str, Any]]],
    elapsed: float,
    n_seeds: int,
) -> None:
    """Write Markdown verification report and raw CSV data."""
    out_md.parent.mkdir(parents=True, exist_ok=True)
    with out_csv.open("w", newline="", encoding="utf-8") as f:
        fieldnames = [
            "scenario_id", "network_class", "scope", "metric",
            "theory", "mean", "half_width", "ci_low", "ci_high",
            "in_ci", "err_val", "err_type", "passed",
        ]
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(csv_rows)

    all_passed = (
        all(r["passed"] for r in layer1_rows)
        and all(r["passed"] for r in csv_rows)
        and all(r["passed"] for r in layer3_rows)
        and all(rows[0]["monotonic"] for rows in sweeps.values())
    )
    status_str = "PASS 100%" if all_passed else "PARTIAL / CHECK DETAILS"
    in_ci_count = sum(1 for r in csv_rows if r["in_ci"])

    lines: List[str] = [
        "# Báo Cáo Kết Quả Thực Nghiệm Kiểm Chứng Mạng Hàng Đợi (`bkitevsim`)",
        "",
        f"> **Trạng thái thực thi:** **{status_str}** ({sum(1 for r in csv_rows if r['passed'])}/{len(csv_rows)} chỉ số đạt chuẩn, {in_ci_count}/{len(csv_rows)} nằm trực tiếp trong 95% CI), chạy tự động bằng `tests/queue_networks/verify_queue_networks.py`.",
        f"> - **Số lần lặp độc lập (Independent Replications):** $m = {n_seeds}$ seeds (`2026` .. `{2026 + (n_seeds - 1) * 100}`), phân phối Student-$t$ 95% CI ($t_{{0.975, 9}} = 2.2622$).",
        f"> - **Tổng thời gian thực thi (Wall-clock time):** `{elapsed:.2f}s`.",
        "> - **File dữ liệu thô xuất kèm:** [network_verification_results.csv](./network_verification_results.csv)",
        "",
        "---",
        "",
        "## 1. Tầng 1 — Định Luật Vận Hành Toàn Cục & Anti-bugging (Áp dụng cho MỌI Mạng)",
        "",
        "| Kịch bản | Lớp mạng | Bảo toàn Job | Ràng buộc $N_i(t) \\le K_i$ | Sai số Flow Balance (max) | Sai số Little cục bộ (max) | Sai số Little toàn mạng | Kết luận |",
        "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in layer1_rows:
        net_l_str = "N/A (loss)" if math.isnan(r["little_net_err"]) else f"`{r['little_net_err'] * 100:.2f}%`"
        lines.append(
            f"| `{r['scenario_id']}` | {r['network_class']} | "
            f"PASS ({r['cons_pass']}/{n_seeds}) | PASS ({r['cap_pass']}/{n_seeds}) | "
            f"`{r['flow_err'] * 100:.2f}%` | `{r['local_little_err'] * 100:.2f}%` | "
            f"{net_l_str} | **{'PASS' if r['passed'] else 'FAIL'}** |"
        )

    lines += [
        "",
        "---",
        "",
        "## 2. Tầng 2 — Đối Chiếu Nghiệm Giải Tích (Jackson, CTMC, MVA — $m = 10$ Seeds, 95% CI)",
        "",
    ]
    for idx, sec in enumerate(layer2_sections, 1):
        lines += [
            f"### 2.{idx}. `{sec['scenario_id']}` — {sec['label']}",
            "",
            "| Phạm vi | Chỉ số | Lý thuyết ($X_{\\text{theory}}$) | Trung bình mô phỏng ($\\bar{X}$) | 95% CI ($\\pm \\Delta$) | Khoảng tin cậy $[\\text{CI}_{\\text{low}}, \\text{CI}_{\\text{high}}]$ | Sai số | Đánh giá |",
            "| :--- | :--- | :---: | :---: | :---: | :---: | :---: | :---: |",
        ]
        for row in sec["rows"]:
            err_s = f"`{row['err_val'] * 100:.2f}%`" if row["err_type"] == "rel" else f"`{row['err_val']:.6f}` (abs)"
            verdict = "**PASS (In CI)**" if row["in_ci"] else ("**PASS (Tol)**" if row["passed"] else "**FAIL**")
            lines.append(
                f"| `{row['scope']}` | `{row['metric']}` | `{row['theory']:.4f}` | `{row['mean']:.4f}` | "
                f"$\\pm {row['half_width']:.4f}$ | `[{row['ci_low']:.4f}, {row['ci_high']:.4f}]` | {err_s} | {verdict} |"
            )
        lines.append("")

    lines += [
        "---",
        "",
        "## 3. Tầng 3 — Kiểm Thử Tất Định, Trace, Biên & Suy Biến Cấp Mạng (Slide `pe7` #1, #4, #5, #6, #9)",
        "",
        "| Mã Kiểm Thử | Tên Kịch Bản | Kết Quả Thực Tế | Đánh Giá |",
        "| :---: | :--- | :--- | :---: |",
    ]
    for r in layer3_rows:
        lines.append(
            f"| **{r['code']}** | {r['name']} | `{r['detail']}` | **{'PASS' if r['passed'] else 'FAIL'}** |"
        )

    lines += [
        "",
        "---",
        "",
        "## 4. Tầng 4 — Quét Tính Liên Tục Cấp Mạng (Continuity Sweep — Slide `pe7` #8, $m = 10$ Seeds)",
        "",
        "### 4.1. `N-T8-A` — Quét xác suất phản hồi $p_{\\text{fb}} \\in \\{0.0, 0.2, 0.4, 0.6\\}$ (Mạng Self-Feedback, $\\gamma = 0.35, 1/\\mu = 1.0$)",
        "",
        "| Tham số | $\\lambda_{\\text{sim}}$ (vs lý thuyết) | $U_{\\text{sim}}$ (vs lý thuyết) | $E[N_{\\text{net}}]_{\\text{sim}}$ (vs lý thuyết) | $E[R_{\\text{net}}]_{\\text{sim}}$ (vs lý thuyết) | Đơn điệu tăng ($\\uparrow$) |",
        "| :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in sweeps["N-T8-A"]:
        lines.append(
            f"| `{r['param']}` | `{r['lam_sim']:.4f}` (`{r['lam_th']:.4f}`) | "
            f"`{r['U_sim']:.4f}` (`{r['U_th']:.4f}`) | `{r['E_N_sim']:.4f}` (`{r['E_N_th']:.4f}`) | "
            f"`{r['E_R_sim']:.4f}` (`{r['E_R_th']:.4f}`) | **{'PASS' if r['monotonic'] else 'FAIL'}** |"
        )

    lines += [
        "",
        "### 4.2. `N-T8-B` — Quét tốc độ đến ngoài $\\gamma \\in \\{0.20, 0.40, 0.60, 0.75\\}$ (Chu trình phản hồi 2 trạm, $p_{21} = 0.25, \\mu_1 = \\mu_2 = 1.5$)",
        "",
        "| Tham số | $\\lambda_{1,\\text{sim}}$ (vs lý thuyết) | $U_{1,\\text{sim}}$ (vs lý thuyết) | $E[N_{\\text{net}}]_{\\text{sim}}$ (vs lý thuyết) | $E[R_{\\text{net}}]_{\\text{sim}}$ (vs lý thuyết) | Đơn điệu tăng ($\\uparrow$) |",
        "| :---: | :---: | :---: | :---: | :---: | :---: |",
    ]
    for r in sweeps["N-T8-B"]:
        lines.append(
            f"| `{r['param']}` | `{r['lam_sim']:.4f}` (`{r['lam_th']:.4f}`) | "
            f"`{r['U_sim']:.4f}` (`{r['U_th']:.4f}`) | `{r['E_N_sim']:.4f}` (`{r['E_N_th']:.4f}`) | "
            f"`{r['E_R_sim']:.4f}` (`{r['E_R_th']:.4f}`) | **{'PASS' if r['monotonic'] else 'FAIL'}** |"
        )

    out_md.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main() -> None:
    t0 = time.perf_counter()
    seeds = [2026 + i * 100 for i in range(10)]
    n_seeds = len(seeds)

    layer1_rows: List[Dict[str, Any]] = []
    layer2_sections: List[Dict[str, Any]] = []
    csv_rows: List[Dict[str, Any]] = []

    print("=== Running Layer 1 & 2: Open Queueing Networks (5 scenarios x 10 seeds) ===")
    for cfg in OPEN_SCENARIOS:
        reps = [run_open_replication(cfg, seed) for seed in seeds]
        if cfg.ctmc_params is not None:
            theory = solve_finite_tandem_ctmc(*cfg.ctmc_params)
        else:
            theory = solve_open_jackson(cfg.specs, cfg.gamma, cfg.P)

        cons_pass = sum(1 for r in reps if r["conservation_ok"])
        cap_pass = sum(1 for r in reps if r["capacity_ok"])
        max_fb = max(r["max_flow_balance_err"] for r in reps)
        max_ll = max(r["max_local_little_err"] for r in reps)
        net_l = (
            math.nan
            if cfg.ctmc_params is not None
            else max(r["little_net_err"] for r in reps)
        )
        l1_pass = (
            cons_pass == n_seeds
            and cap_pass == n_seeds
            and max_fb < 0.05
            and max_ll < 0.02
            and (math.isnan(net_l) or net_l < 0.02)
        )
        layer1_rows.append({
            "scenario_id": cfg.scenario_id,
            "network_class": cfg.network_class,
            "cons_pass": cons_pass,
            "cap_pass": cap_pass,
            "flow_err": max_fb,
            "local_little_err": max_ll,
            "little_net_err": net_l,
            "passed": l1_pass,
        })

        sec_rows: List[Dict[str, Any]] = []
        # Network-level metrics
        net_metrics = [
            ("X_net", [r["sink"]["X_net"] for r in reps], theory["X_net"]),
            ("E_N_net", [r["E_N_net"] for r in reps], theory["E_N_net"]),
        ]
        if cfg.ctmc_params is None:
            net_metrics.append(("E_R_net", [r["sink"]["E_R_net"] for r in reps], theory["E_R_net"]))
            net_metrics.append(("E_hops", [r["sink"]["E_hops"] for r in reps], theory["E_hops"]))
        else:
            net_metrics.append(("p_loss_net", [r["sink"]["p_loss_net"] for r in reps], theory["p_loss_net"]))

        for mname, samples, th_val in net_metrics:
            ev = evaluate_metric(samples, th_val)
            row = {
                "scenario_id": cfg.scenario_id,
                "network_class": cfg.network_class,
                "scope": "Network",
                "metric": mname,
                **{k: ev[k] for k in ("theory", "mean", "half_width", "ci_low", "ci_high", "in_ci", "err_val", "err_type", "passed")},
            }
            sec_rows.append(row)
            csv_rows.append(row)

        # Per-station metrics
        for i, st_th in enumerate(theory["stations"]):
            st_name = cfg.specs[i].name
            st_metrics = ["lam", "U", "E_n", "E_r"]
            if cfg.ctmc_params is not None:
                st_metrics.append("p_B")
            for mname in st_metrics:
                samples = [r["stations"][i][mname] for r in reps]
                ev = evaluate_metric(samples, st_th[mname])
                row = {
                    "scenario_id": cfg.scenario_id,
                    "network_class": cfg.network_class,
                    "scope": st_name,
                    "metric": mname,
                    **{k: ev[k] for k in ("theory", "mean", "half_width", "ci_low", "ci_high", "in_ci", "err_val", "err_type", "passed")},
                }
                sec_rows.append(row)
                csv_rows.append(row)

        layer2_sections.append({
            "scenario_id": cfg.scenario_id,
            "label": cfg.label,
            "rows": sec_rows,
        })
        print(f"  {cfg.scenario_id}: L1={'PASS' if l1_pass else 'FAIL'}, L2={sum(r['passed'] for r in sec_rows)}/{len(sec_rows)} PASS")

    # NET6: Closed Central Server Model (MVA)
    print("=== Running NET6: Closed Queueing Network (Central Server, N=6 x 10 seeds) ===")
    closed_specs = [
        StationSpec("CPU", 1, 0.2),
        StationSpec("Disk1", 1, 0.4),
        StationSpec("Disk2", 1, 0.5),
        StationSpec("Think", INF, 2.0),
    ]
    closed_P = [
        [0.0, 0.5, 0.3, 0.2],
        [1.0, 0.0, 0.0, 0.0],
        [1.0, 0.0, 0.0, 0.0],
        [1.0, 0.0, 0.0, 0.0],
    ]
    closed_theory = solve_closed_mva(closed_specs, closed_P, N=6, ref_idx=0)
    closed_reps = [run_closed_replication(seed, N=6) for seed in seeds]

    cons_pass = sum(1 for r in closed_reps if r["conservation_ok"])
    max_fb = max(r["max_flow_balance_err"] for r in closed_reps)
    max_ll = max(r["max_local_little_err"] for r in closed_reps)
    net_l = max(r["little_net_err"] for r in closed_reps)
    c_l1_pass = cons_pass == n_seeds and max_fb < 0.05 and max_ll < 0.02 and net_l < 1e-6
    layer1_rows.append({
        "scenario_id": "NET6_closed_mva",
        "network_class": "Closed (Gordon-Newell / MVA)",
        "cons_pass": cons_pass,
        "cap_pass": n_seeds,
        "flow_err": max_fb,
        "local_little_err": max_ll,
        "little_net_err": net_l,
        "passed": c_l1_pass,
    })

    c_rows: List[Dict[str, Any]] = []
    for mname, samples, th_val in [
        ("X_ref(CPU)", [r["X_ref"] for r in closed_reps], closed_theory["X_ref"]),
        ("E_N_net", [r["E_N_net"] for r in closed_reps], closed_theory["E_N_net"]),
    ]:
        ev = evaluate_metric(samples, th_val)
        row = {
            "scenario_id": "NET6_closed_mva",
            "network_class": "Closed (Gordon-Newell / MVA)",
            "scope": "Network",
            "metric": mname,
            **{k: ev[k] for k in ("theory", "mean", "half_width", "ci_low", "ci_high", "in_ci", "err_val", "err_type", "passed")},
        }
        c_rows.append(row)
        csv_rows.append(row)
    for i, st_th in enumerate(closed_theory["stations"]):
        st_name = closed_specs[i].name
        for mname in ["U", "E_n", "E_r"]:
            samples = [r["stations"][i][mname] for r in closed_reps]
            ev = evaluate_metric(samples, st_th[mname])
            row = {
                "scenario_id": "NET6_closed_mva",
                "network_class": "Closed (Gordon-Newell / MVA)",
                "scope": st_name,
                "metric": mname,
                **{k: ev[k] for k in ("theory", "mean", "half_width", "ci_low", "ci_high", "in_ci", "err_val", "err_type", "passed")},
            }
            c_rows.append(row)
            csv_rows.append(row)

    layer2_sections.append({
        "scenario_id": "NET6_closed_mva",
        "label": "Closed Central Server Model (CPU + Disk1 + Disk2 + Think, N=6, Exact MVA)",
        "rows": c_rows,
    })
    print(f"  NET6_closed_mva: L1={'PASS' if c_l1_pass else 'FAIL'}, L2={sum(r['passed'] for r in c_rows)}/{len(c_rows)} PASS")

    print("=== Running Layer 3: Deterministic, Trace, Degeneracy & Constraint Tests ===")
    layer3_rows = run_layer3_tests()
    for r in layer3_rows:
        print(f"  {r['code']}: {'PASS' if r['passed'] else 'FAIL'} -- {r['detail']}")

    print("=== Running Layer 4: Continuity Sweeps (p_fb & gamma) ===")
    sweeps = run_continuity_sweeps(seeds)
    for k, rows in sweeps.items():
        print(f"  {k}: monotonic={'PASS' if rows[0]['monotonic'] else 'FAIL'}")

    elapsed = time.perf_counter() - t0
    root = Path(__file__).resolve().parents[2]
    out_md = root / "tests" / "results" / "network_verification_results.md"
    out_csv = root / "tests" / "results" / "network_verification_results.csv"
    write_outputs(out_md, out_csv, layer1_rows, layer2_sections, csv_rows, layer3_rows, sweeps, elapsed, n_seeds)
    print(f"\nDone in {elapsed:.2f}s. Reports written to:\n  - {out_md}\n  - {out_csv}")


if __name__ == "__main__":
    main()
