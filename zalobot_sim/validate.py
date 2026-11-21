"""Verification suite: is the simulator built right?

Part A - each of the six stations alone, fed by a Poisson source, against
         its closed-form result (rho, L, W, P_block), 3 replications.
Part B - the full bot network: flow conservation, Little's law, causality,
         async task/future lifecycle, determinism and end-to-end means.
"""
from __future__ import annotations

import csv
import json
import math
import os
import random
from concurrent.futures import ProcessPoolExecutor
from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from . import analytic
from .config import BotConfig
from .engine import SimEventLoop, SimLP, quiet_framework_logs
from .model import run as run_bot
from bkitevsim.models.queueing import (
    INF,
    MM1KStation,
    MM1Station,
    MMcKStation,
    MMcStation,
    MMInfStation,
    MMnnStation,
)
from .stations import Ev, Job
from .stats import mean_ci


@dataclass
class StationCase:
    """One single-station verification experiment."""

    label: str
    kendall: str
    lam: float
    mean_service: float
    c: float
    k: float


CASES = [
    StationCase("sqlite-writer rho=0.8", "M/M/1", 32.0, 0.025, 1, INF),
    StationCase("ingress rho=0.9 K=20", "M/M/1/K", 45.0, 0.02, 1, 20),
    StationCase("zalo-platform", "M/M/inf", 5.0, 0.3, INF, INF),
    StationCase("llm-api n=4 a=2.5", "M/M/n/n", 1.0, 2.5, 4, 4),
    StationCase("db-pool c=2 rho=0.75", "M/M/c", 10.0, 0.15, 2, INF),
    StationCase("reply-sender c=4 K=10 rho=0.9", "M/M/c/K", 18.0, 0.2, 4, 10),
]


class PoissonSourceLP(SimLP):
    """Send JOB_ARRIVAL events with exponential gaps until ``horizon``."""

    def __init__(self, lp_id: int, target: int, lam: float, horizon: float, seed: int) -> None:
        """Create a Poisson source feeding ``target``."""
        super().__init__(lp_id, "source")
        self.target = target
        self.lam = lam
        self.horizon = horizon
        self.rng = random.Random(seed)

    async def coroutine_run(self) -> None:
        """Await exponential gaps in virtual time and emit one job after each."""
        while True:
            gap = self.rng.expovariate(self.lam)
            if self.now + gap >= self.horizon:
                return
            await self.advance_time(gap)
            self.emit(self.target, Ev.JOB_ARRIVAL, Job("probe"))


def _make_station(case: StationCase, window: tuple, seed: int):
    """Build the station class that matches ``case.kendall``."""
    kw = {"window": window, "seed": seed}
    s = case.mean_service
    if case.kendall == "M/M/1":
        return MM1Station(2, case.label, s, **kw)
    if case.kendall == "M/M/1/K":
        return MM1KStation(2, case.label, int(case.k), s, **kw)
    if case.kendall == "M/M/inf":
        return MMInfStation(2, case.label, s, **kw)
    if case.kendall == "M/M/n/n":
        return MMnnStation(2, case.label, int(case.c), s, **kw)
    if case.kendall == "M/M/c":
        return MMcStation(2, case.label, int(case.c), s, **kw)
    return MMcKStation(2, case.label, int(case.c), int(case.k), s, **kw)


def run_station_case(case: StationCase, seed: int, jobs: int) -> Dict[str, Any]:
    """Simulate one station alone for about ``jobs`` arrivals and return its summary."""
    horizon = jobs / case.lam
    warmup = 0.05 * horizon
    loop = SimEventLoop(end_time=horizon + 50 * case.mean_service)
    station = _make_station(case, (warmup, horizon), seed)
    source = PoissonSourceLP(1, 2, case.lam, horizon, seed + 7)
    for lp in (source, station):
        loop.register_lp(lp)
        lp.set_event_loop(loop)
    loop.run()
    out = station.summary()
    out["causality_violations"] = loop.trace.violations
    return out


@dataclass
class Check:
    """One row of the verification report."""

    part: str
    name: str
    expected: str
    measured: str
    passed: bool
    detail: str = ""


def _fmt(x: float) -> str:
    """Format a number compactly for the report."""
    if isinstance(x, float) and (math.isnan(x) or math.isinf(x)):
        return str(x)
    return f"{x:.4g}"


def _close(measured: float, expected: float, half: float, rel: float, abs_tol: float) -> bool:
    """Return True if ``expected`` lies within the CI, a relative or an absolute tolerance."""
    err = abs(measured - expected)
    return err <= max(half if not math.isnan(half) else 0.0, rel * abs(expected), abs_tol)


def part_a(reps: int, jobs: int, workers: Optional[int]) -> List[Check]:
    """Compare each isolated station with its analytic model."""
    checks: List[Check] = []
    tasks = [(case, 100 + r) for case in CASES for r in range(reps)]
    with ProcessPoolExecutor(max_workers=workers, initializer=quiet_framework_logs) as pool:
        results = list(pool.map(run_station_case, *zip(*tasks), [jobs] * len(tasks)))
    for case in CASES:
        runs = [res for (cs, _), res in zip(tasks, results) if cs is case]
        theory = analytic.predict(case.c, case.k, case.lam, 1 / case.mean_service)
        metrics = ["rho", "L", "W"] + (["p_block"] if not math.isinf(case.k) else [])
        for m in metrics:
            mean, half = mean_ci([r[m] for r in runs])
            abs_tol = 0.005 if m == "p_block" else 0.0
            ok = _close(mean, theory[m], half, 0.05, abs_tol)
            rel = abs(mean - theory[m]) / theory[m] if theory[m] else 0.0
            checks.append(Check("A", f"{case.kendall:8s} {case.label}: {m}",
                                _fmt(theory[m]), f"{_fmt(mean)} +/- {_fmt(half)}",
                                ok, f"rel.err {rel:.1%}"))
        viol = sum(r["causality_violations"] for r in runs)
        checks.append(Check("A", f"{case.kendall:8s} {case.label}: causality", "0",
                            str(viol), viol == 0))
    return checks


def part_b(cfg: BotConfig) -> List[Check]:
    """Check invariants and analytic means on the full bot network."""
    res = run_bot(cfg)
    again = run_bot(cfg)
    st = res["stations"]
    asy = res["async"]
    e2e = res["end_to_end"]
    eng = res["engine"]
    d = asy["dispatched"]
    checks: List[Check] = []

    def add(name: str, expected: Any, measured: Any, ok: bool, detail: str = "") -> None:
        checks.append(Check("B", name, str(expected), str(measured), ok, detail))

    # 1. Conservation inside every station.
    for name, s in st.items():
        out = s["total_rejected"] + s["completed"] + s["cancelled"] + s["in_system_end"]
        add(f"conservation {name}", s["total_arrivals"], out, out == s["total_arrivals"],
            "arrivals = rejected + completed + cancelled + left")
    # 2. Flow balance between LPs (routing is wired correctly).
    add("platform -> ingress", st["zalo-platform"]["completed"],
        st["ingress-dispatcher"]["total_arrivals"],
        st["zalo-platform"]["completed"] == st["ingress-dispatcher"]["total_arrivals"])
    add("every dispatched msg logged", st["ingress-dispatcher"]["completed"],
        st["sqlite-writer"]["total_arrivals"],
        st["ingress-dispatcher"]["completed"] == st["sqlite-writer"]["total_arrivals"])
    db_expected = d["tra"] + 2 * d["tomtat"]
    add("DB requests = tra + 2*tomtat (gather)", db_expected,
        st["db-read-pool"]["total_arrivals"], db_expected == st["db-read-pool"]["total_arrivals"])
    llm_expected = d["ask"] + d["tomtat"]
    add("LLM requests = ask + tomtat", llm_expected, st["llm-api"]["total_arrivals"],
        llm_expected == st["llm-api"]["total_arrivals"])
    add("one reply per finished task", asy["tasks_done"], st["reply-sender"]["total_arrivals"],
        asy["tasks_done"] == st["reply-sender"]["total_arrivals"])
    # 3. Little's law L = lambda_eff * W for every finite station.
    span = cfg.horizon - cfg.warmup
    for name, s in st.items():
        lam_eff = s["accepted"] / span
        little = lam_eff * s["W"]
        ok = _close(s["L"], little, math.nan, 0.03, 1e-3)
        add(f"Little's law {name}", _fmt(little), _fmt(s["L"]), ok, "L vs lambda_eff*W")
    # 4. Causality and engine health.
    add("causality violations", 0, eng["causality_violations"], eng["causality_violations"] == 0)
    add("messages left unfinished", 0, e2e["pending"], e2e["pending"] == 0)
    # 5. Async lifecycle.
    done = asy["tasks_done"] + asy["tasks_failed"] + asy["tasks_cancelled"]
    add("tasks created = finished", asy["tasks_created"], done, done == asy["tasks_created"])
    add("tasks failed", 0, asy["tasks_failed"], asy["tasks_failed"] == 0)
    add("pending futures after drain", 0, asy["pending_futures"], asy["pending_futures"] == 0)
    add("timeouts = cancels = LLM cancelled", asy["timeouts"],
        f'{asy["cancels_sent"]} / {st["llm-api"]["cancelled"]}',
        asy["timeouts"] == asy["cancels_sent"] == st["llm-api"]["cancelled"])
    # 6. Determinism: same seed, same answer.
    same = json.dumps(res["end_to_end"], sort_keys=True) == json.dumps(again["end_to_end"],
                                                                        sort_keys=True)
    add("same seed -> identical results", "identical", "identical" if same else "different", same)
    # 7. End-to-end means vs sum of analytic station sojourn times (Jackson approx).
    w = {}
    for name, s in st.items():
        lam = s["lam"]
        w[name] = analytic.predict(s["c"], s["K"], lam, 1 / s["mean_service"])["W"]
    base = w["zalo-platform"] + w["ingress-dispatcher"] + w["reply-sender"]
    for cmd, expected in (("help", base), ("tra", base + w["db-read-pool"])):
        measured = e2e["per_class"][cmd]["rt_mean"]
        add(f"E2E mean /{cmd} vs theory", _fmt(expected), _fmt(measured),
            _close(measured, expected, math.nan, 0.05, 0.0),
            f"rel.err {abs(measured - expected) / expected:.1%}")
    blk = analytic.erlang_b(cfg.llm_slots, st["llm-api"]["lam"] * cfg.llm_service)
    add("LLM blocking vs Erlang-B", _fmt(blk), _fmt(st["llm-api"]["p_block"]),
        _close(st["llm-api"]["p_block"], blk, math.nan, 0.10, 0.01))
    return checks


def run_validation(reps: int = 3, jobs: int = 20000, workers: Optional[int] = None,
                   out_dir: Optional[str] = "results") -> bool:
    """Run parts A and B, print the report, optionally save CSV; return overall pass."""
    checks = part_a(reps, jobs, workers) + part_b(BotConfig())
    width = max(len(c.name) for c in checks)
    print(f"{'part':4s} {'check':{width}s} {'expected':>12s} {'measured':>22s}  result")
    for c in checks:
        status = "PASS" if c.passed else "FAIL"
        print(f"{c.part:4s} {c.name:{width}s} {c.expected:>12s} {c.measured:>22s}  {status}"
              f"  {c.detail}")
    passed = sum(c.passed for c in checks)
    print(f"\n{passed}/{len(checks)} checks passed")
    if out_dir:
        os.makedirs(out_dir, exist_ok=True)
        path = os.path.join(out_dir, "validation.csv")
        with open(path, "w", newline="", encoding="utf-8") as fh:
            writer = csv.writer(fh)
            writer.writerow(["part", "check", "expected", "measured", "passed", "detail"])
            for c in checks:
                writer.writerow([c.part, c.name, c.expected, c.measured, c.passed, c.detail])
        print(f"saved {path}")
    return passed == len(checks)
