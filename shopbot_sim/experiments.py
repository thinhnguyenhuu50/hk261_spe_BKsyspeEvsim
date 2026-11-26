"""Experiments E1-E6 (doc/experiments.md): replications, summaries and CSV output.

* E1-E5 vary one factor of design Table 2.4 at a time; the other factors
  stay at their defaults (one-factor-at-a-time design).
* E6 is a 2^(5-1) fractional factorial design (resolution V, I = ABCDE) with
  r replications. It estimates the effect of all five factors and of their
  two-factor interactions from 16 configurations instead of 32.
* Every configuration runs m independent replications. Replication i uses
  seed ``base_seed + i`` in every configuration (common random numbers).
"""
from __future__ import annotations

import csv
import itertools
import math
import os
import statistics
import sys
import time
from concurrent.futures import ProcessPoolExecutor, as_completed
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence, Tuple

from . import analytic
from .config import DEADLINE_S2, DEADLINE_S3, NODES, ShopBotConfig
from .engine import quiet_framework_logs
from .metrics import mean_ci, t95
from .network import create_shopbot_sim

RESULTS_DIR = Path(__file__).resolve().parents[1] / "results"

#: Metrics summarised for every configuration (mean, 95% CI, analytic value).
SUMMARY_METRICS: Tuple[str, ...] = (
    "E_R_S2", "E_R_S3", "E_R_ask", "E_R_S1", "p95_R_S2", "p95_R_S3", "E_T_err",
    "P_S2", "P_S3", "P_err", "reads_S3", "llm_calls_per_question",
    *(f"{n}_{k}" for n in NODES for k in ("lam", "U", "E_n", "E_r", "E_w")),
)
#: Design metrics printed by ``python -m shopbot_sim run`` (``--all`` prints all).
DESIGN_METRICS: Tuple[str, ...] = (
    "E_R_S2", "E_R_S3", "E_R_ask", "E_R_S1", "p95_R_S2", "p95_R_S3", "E_T_err", "P_err",
    "reads_S3", "classifier_U", "llm_U", "read_U", "reply_U", "write_U",
    "llm_E_w", "read_E_w", "write_E_w",
)


@dataclass(frozen=True)
class Experiment:
    """One-factor-at-a-time experiment: ``factor`` takes every value of ``levels``."""

    name: str
    factor: str
    levels: Tuple[Any, ...]
    goal: str
    title: str


#: E1-E5: the levels of design Table 2.4.
EXPERIMENTS: Tuple[Experiment, ...] = (
    Experiment("E1", "c_llm", (7, 8, 10, 12), "G1", "Number of LLM servers c_LLM"),
    Experiment("E2", "lam", (1, 2, 3, 4, 5, 5.2, 5.4, 5.6, 5.8, 6, 6.5), "G2",
               "Total arrival rate lambda (N_chat = 10 lambda)"),
    Experiment("E3", "q", (0.1, 0.2, 0.3), "G1, G2", "Share of /ask questions q"),
    Experiment("E4", "p", (0.2, 0.5, 0.6), "G1, G2", "Probability of a database read p"),
    Experiment("E5", "c_read", (1, 2, 4), "G1", "Number of concurrent reads c_read"),
)

#: E6: factor -> (low level, high level), all taken from design Table 2.4.
FACTORIAL: Dict[str, Tuple[Any, Any]] = {
    "c_llm": (8, 12), "c_read": (1, 4), "lam": (4, 5), "q": (0.2, 0.3), "p": (0.2, 0.5),
}
FACTORIAL_RESPONSES: Tuple[str, ...] = ("E_R_S2", "E_R_S3", "llm_U")
_LETTERS = "ABCDE"


# ------------------------------------------------------------------ running
def _run_job(cfg: ShopBotConfig, with_samples: bool) -> Dict[str, Any]:
    """Run one replication in a worker process (top-level so it can be pickled)."""
    net = create_shopbot_sim(cfg)
    result = net.run()
    if with_samples:
        result["samples"] = net.bot.samples
    return result


def default_workers() -> int:
    """Return a worker count that leaves one CPU free."""
    return max(1, (os.cpu_count() or 2) - 1)


def run_batch(configs: Dict[str, ShopBotConfig], reps: int, workers: int,
              with_samples: bool = False, label: str = "") -> Dict[str, List[Dict[str, Any]]]:
    """Run ``reps`` replications of every configuration, in parallel processes.

    Replication i of every configuration uses seed ``cfg.seed + i``.

    Returns:
        Mapping key -> list of run results ordered by replication index.
    """
    jobs = [(key, i, cfg.replace(seed=cfg.seed + i))
            for key, cfg in configs.items() for i in range(reps)]
    results: Dict[str, List[Optional[Dict[str, Any]]]] = {k: [None] * reps for k in configs}
    start = time.perf_counter()

    def done(n: int, key: str, i: int) -> None:
        print(f"\r  {label} {n}/{len(jobs)} runs done ({time.perf_counter() - start:5.0f} s)"
              f" last: {key} rep {i}".ljust(100), end="", flush=True)

    quiet_framework_logs()
    if workers <= 1:
        for n, (key, i, cfg) in enumerate(jobs, 1):
            results[key][i] = _run_job(cfg, with_samples)
            done(n, key, i)
    else:
        with ProcessPoolExecutor(max_workers=workers, initializer=quiet_framework_logs) as pool:
            futures = {pool.submit(_run_job, cfg, with_samples): (key, i) for key, i, cfg in jobs}
            for n, fut in enumerate(as_completed(futures), 1):  # consume as they finish
                key, i = futures[fut]
                results[key][i] = fut.result()
                done(n, key, i)
    print()
    return {k: [r for r in v if r is not None] for k, v in results.items()}


# ---------------------------------------------------------------- summaries
def analytic_value(metric: str, th: Dict[str, Any]) -> float:
    """Return the analytic counterpart of a summary metric (NaN if none)."""
    if metric in th and isinstance(th[metric], (int, float)):
        return float(th[metric])
    node, _, key = metric.partition("_")
    if node in th["nodes"] and key in th["nodes"][node]:
        return float(th["nodes"][node][key])
    return math.nan


def summarize(cfg: ShopBotConfig, runs: List[Dict[str, Any]]) -> Dict[str, Any]:
    """Return one summary row: factor values, mean and CI per metric, analytic values."""
    th = analytic.analyze(cfg)
    row: Dict[str, Any] = {"lam": cfg.lam, "n_chat": cfg.n_chat, "c_llm": cfg.c_llm,
                           "c_read": cfg.c_read, "q": cfg.q, "p": cfg.p, "f": cfg.f,
                           "reps": len(runs), "window": cfg.window}
    for metric in SUMMARY_METRICS:
        mean, half = mean_ci(r[metric] for r in runs)
        row[f"{metric}_mean"] = mean
        row[f"{metric}_ci"] = half
        row[f"{metric}_th"] = analytic_value(metric, th)
    finite = [n for n in NODES if not math.isinf(cfg.servers(n))]
    row["bottleneck"] = max(finite, key=lambda n: row[f"{n}_U_mean"])
    row["bottleneck_th"] = th["bottleneck"]
    row["meets_deadlines"] = int(
        row["E_R_S2_mean"] + _nz(row["E_R_S2_ci"]) <= DEADLINE_S2
        and row["E_R_S3_mean"] + _nz(row["E_R_S3_ci"]) <= DEADLINE_S3
        and all(row[f"{n}_U_mean"] < 1.0 for n in finite))
    row["meets_deadlines_th"] = int(th["meets_deadlines"])
    row["checks_ok"] = int(all(r["check_ok"] for r in runs))
    row["events_per_run"] = statistics.fmean(r["events"] for r in runs)
    row["wall_per_run"] = statistics.fmean(r["wall_time"] for r in runs)
    return row


def _nz(x: float) -> float:
    """Return ``x`` or 0 when it is NaN (a single replication has no CI)."""
    return 0.0 if math.isnan(x) else x


# ---------------------------------------------------------------- factorial
def factorial_design() -> List[Tuple[Tuple[int, ...], Dict[str, Any]]]:
    """Return the 16 runs of the 2^(5-1) design: signs (A..E) and factor levels.

    A..D follow the standard order of a 2^4 design and E = ABCD, so the
    defining relation is I = ABCDE (resolution V).
    """
    factors = list(FACTORIAL)
    runs = []
    for bits in itertools.product((-1, 1), repeat=4):
        signs = tuple(reversed(bits))  # A changes fastest (standard order)
        signs = signs + (math.prod(signs),)
        levels = {f: FACTORIAL[f][0 if s < 0 else 1] for f, s in zip(factors, signs)}
        runs.append((signs, levels))
    return runs


def factorial_analysis(design: List[Tuple[Tuple[int, ...], Dict[str, Any]]],
                       responses: List[List[float]]) -> List[Dict[str, Any]]:
    """Estimate effects and allocation of variation of a replicated 2^(5-1) design.

    Args:
        design: Output of :func:`factorial_design`.
        responses: ``responses[j]`` = the r replicated responses of run j.

    Returns:
        One row per effect (I, A..E, AB..DE): estimate q, 95% CI and the share of
        the total variation (SST) it explains, plus a row for the error.
    """
    n = len(design)
    r = len(responses[0])
    means = [statistics.fmean(ys) for ys in responses]
    grand = statistics.fmean(means)
    sst = sum((y - grand) ** 2 for ys in responses for y in ys)
    sse = sum((y - m) ** 2 for ys, m in zip(responses, means) for y in ys)
    df_e = n * (r - 1)
    s_q = math.sqrt(sse / df_e) / math.sqrt(n * r) if df_e > 0 else math.nan
    half = t95(df_e) * s_q if df_e > 0 else math.nan
    effects: List[Tuple[str, Tuple[int, ...]]] = [("I", ())]
    effects += [(_LETTERS[i], (i,)) for i in range(5)]
    effects += [(_LETTERS[i] + _LETTERS[j], (i, j)) for i, j in itertools.combinations(range(5), 2)]
    rows = []
    for name, cols in effects:
        signs = [math.prod(s[c] for c in cols) for s, _ in design]
        q = sum(sg * m for sg, m in zip(signs, means)) / n
        ss = n * r * q * q if cols else math.nan
        rows.append({"effect": name, "factors": ":".join(list(FACTORIAL)[c] for c in cols) or "mean",
                     "q": q, "ci": half, "significant": int(abs(q) > half) if cols else 1,
                     "share": ss / sst if cols and sst > 0 else math.nan})
    rows.append({"effect": "error", "factors": "replications", "q": math.nan, "ci": math.nan,
                 "significant": 0, "share": sse / sst if sst > 0 else math.nan})
    return rows


# ------------------------------------------------------------------- output
def write_csv(path: Path, rows: List[Dict[str, Any]]) -> None:
    """Write ``rows`` (dicts with the same keys) to ``path`` as UTF-8 CSV."""
    path.parent.mkdir(parents=True, exist_ok=True)
    keys: List[str] = []
    for row in rows:
        keys += [k for k in row if k not in keys]
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=keys)
        writer.writeheader()
        for row in rows:
            writer.writerow({k: _fmt(row.get(k, "")) for k in keys})


def _fmt(value: Any) -> Any:
    """Format floats with 6 significant digits for compact CSV files."""
    if isinstance(value, float):
        return "nan" if math.isnan(value) else f"{value:.6g}"
    return value


def read_csv(path: Path) -> List[Dict[str, Any]]:
    """Read a CSV written by :func:`write_csv`, converting numbers back to float."""
    with open(path, newline="", encoding="utf-8") as fh:
        rows = list(csv.DictReader(fh))
    for row in rows:
        for k, v in row.items():
            try:
                row[k] = float(v)
            except (TypeError, ValueError):
                pass
    return rows


# --------------------------------------------------------------------- main
def run_experiments(base: ShopBotConfig, reps: int = 10, factorial_reps: int = 5,
                    workers: Optional[int] = None, out_dir: Path = RESULTS_DIR,
                    warmup_reps: int = 10, warmup_window: float = 5000.0) -> Dict[str, Any]:
    """Run E1-E6 and the warm-up study, write CSV files and return the summaries."""
    workers = workers or default_workers()
    out_dir = Path(out_dir)
    t0 = time.perf_counter()

    # E1-E5: distinct configurations only (the default appears in every experiment).
    configs: Dict[str, ShopBotConfig] = {}
    members: List[Tuple[Experiment, Any, str]] = []
    for exp in EXPERIMENTS:
        for level in exp.levels:
            cfg = base.with_factor(exp.factor, level)
            configs.setdefault(cfg.key(), cfg)
            members.append((exp, level, cfg.key()))
    print(f"E1-E5: {len(configs)} configurations x {reps} replications, {workers} workers")
    ofat_runs = run_batch(configs, reps, workers, label="E1-E5")

    summary_rows, run_rows = [], []
    for exp, level, key in members:
        row = {"experiment": exp.name, "factor": exp.factor, "level": level,
               **summarize(configs[key], ofat_runs[key])}
        summary_rows.append(row)
    for key, runs in ofat_runs.items():
        for i, r in enumerate(runs):
            run_rows.append({"config": key, "rep": i, **{k: v for k, v in r.items()
                                                          if not isinstance(v, (list, dict))}})

    # E6: replicated fractional factorial design.
    design = factorial_design()
    fac_configs = {}
    for signs, levels in design:
        cfg = base
        for factor, level in levels.items():
            cfg = cfg.with_factor(factor, level)
        if not analytic.analyze(cfg)["stable"]:
            raise ValueError(f"factorial run {levels} is unstable; change the levels")
        fac_configs["".join("+" if s > 0 else "-" for s in signs)] = cfg
    print(f"E6: 2^(5-1) design, {len(fac_configs)} configurations x {factorial_reps} replications")
    fac_runs = run_batch(fac_configs, factorial_reps, workers, label="E6")
    fac_rows = []
    for (signs, levels), (code, cfg) in zip(design, fac_configs.items()):
        fac_rows.append({"run": code, **levels, **summarize(cfg, fac_runs[code])})
    effect_rows = []
    for response in FACTORIAL_RESPONSES:
        ys = [[r[response] for r in fac_runs[code]] for code in fac_configs]
        for row in factorial_analysis(design, ys):
            effect_rows.append({"response": response, **row})

    # Warm-up study: state trajectory from the empty system (Jain: initial deletion).
    warm = {}
    for lam in (5.0, 6.5):
        cfg = base.with_lambda(lam).replace(warmup=0.0, window=warmup_window, drain=0.0)
        warm[lam] = cfg
    print(f"Warm-up study: lambda in {list(warm)} x {warmup_reps} replications")
    warm_runs = run_batch({str(k): v for k, v in warm.items()}, warmup_reps, workers,
                          with_samples=True, label="warm-up")
    warm_rows = warmup_rows(warm_runs)

    write_csv(out_dir / "summary.csv", summary_rows)
    write_csv(out_dir / "runs.csv", run_rows)
    write_csv(out_dir / "factorial_runs.csv", fac_rows)
    write_csv(out_dir / "factorial_effects.csv", effect_rows)
    write_csv(out_dir / "warmup.csv", warm_rows)
    elapsed = time.perf_counter() - t0
    print(f"Results written to {out_dir} in {elapsed:.0f} s")
    conclusions = conclude(summary_rows, base)
    print_conclusions(conclusions, effect_rows)
    return {"summary": summary_rows, "effects": effect_rows, "conclusions": conclusions}


def warmup_rows(warm_runs: Dict[str, List[Dict[str, Any]]]) -> List[Dict[str, Any]]:
    """Average the bot's state samples over replications, per arrival rate."""
    rows = []
    for lam, runs in warm_runs.items():
        series = [r["samples"] for r in runs]
        for k in range(min(len(s) for s in series)):
            t = series[0][k][0]
            flight = [s[k][1] for s in series]
            at_llm = [s[k][2] for s in series]
            rows.append({"lam": float(lam), "t": t, "questions_in_flight": statistics.fmean(flight),
                         "jobs_at_llm": statistics.fmean(at_llm)})
    return rows


def conclude(summary_rows: List[Dict[str, Any]], base: ShopBotConfig) -> Dict[str, Any]:
    """Derive the answers to goals G1 and G2 from the summaries of E1 and E2."""
    e1 = sorted((r for r in summary_rows if r["experiment"] == "E1"), key=lambda r: r["level"])
    e2 = sorted((r for r in summary_rows if r["experiment"] == "E2"), key=lambda r: r["level"])
    ok_c = [r["level"] for r in e1 if r["meets_deadlines"]]
    lam_max = 0.0
    for r in e2:
        if not r["meets_deadlines"]:
            break
        lam_max = r["level"]
    return {
        "g1_min_c_llm": min(ok_c) if ok_c else None,
        "g2_lambda_max_sim": lam_max,
        "g2_chats_max_sim": round(lam_max / base.lambda_chat),
        "g2_lambda_max_th": analytic.lambda_max(base),
        "g2_bottleneck": e2[-1]["bottleneck"] if e2 else None,
        "stability_limits": analytic.stability_limit(base),
    }


def print_conclusions(c: Dict[str, Any], effect_rows: List[Dict[str, Any]]) -> None:
    """Print the answers to G1 and G2 and the largest factorial effects."""
    print("\nG1: smallest c_LLM meeting E[R_S2] <= 3 s and E[R_S3] <= 9 s (95% CI):",
          c["g1_min_c_llm"])
    print(f"G2: lambda_max (simulation, design levels) = {c['g2_lambda_max_sim']:g} msg/s "
          f"= {c['g2_chats_max_sim']} chats; analytic = {c['g2_lambda_max_th']:.3f} msg/s")
    print("    first node to saturate:", c["g2_bottleneck"], "| U = 1 at lambda =",
          {k: round(v, 2) for k, v in c["stability_limits"].items()})
    for response in FACTORIAL_RESPONSES:
        rows = [r for r in effect_rows if r["response"] == response and r["effect"] != "I"]
        top = sorted(rows, key=lambda r: -_nz(r["share"]))[:4]
        print(f"E6 {response}: " + ", ".join(f"{r['factors']} {100 * r['share']:.1f}%" for r in top))


def replicate(cfg: ShopBotConfig, reps: int, workers: Optional[int] = None) -> List[Dict[str, Any]]:
    """Run ``reps`` replications of one configuration (CLI ``run``)."""
    return run_batch({cfg.key(): cfg}, reps, workers or default_workers(), label="run")[cfg.key()]


def format_table(rows: Sequence[Sequence[Any]], header: Sequence[str]) -> str:
    """Return a plain-text table (right-aligned columns)."""
    cells = [[str(h) for h in header]] + [[str(c) for c in row] for row in rows]
    widths = [max(len(r[i]) for r in cells) for i in range(len(header))]
    lines = ["  ".join(c.rjust(w) for c, w in zip(r, widths)) for r in cells]
    lines.insert(1, "  ".join("-" * w for w in widths))
    return "\n".join(lines)


def print_summary(cfg: ShopBotConfig, runs: List[Dict[str, Any]],
                  metrics: Iterable[str] = SUMMARY_METRICS, stream=sys.stdout) -> Dict[str, Any]:
    """Print simulation mean +/- 95% CI next to the analytic value for each metric."""
    row = summarize(cfg, runs)
    table = []
    for m in metrics:
        mean, half, th = row[f"{m}_mean"], row[f"{m}_ci"], row[f"{m}_th"]
        err = "" if math.isnan(th) or th == 0 else f"{100 * (mean - th) / th:+.2f}%"
        inside = "" if math.isnan(th) or math.isnan(half) else ("yes" if abs(mean - th) <= half else "no")
        table.append((m, f"{mean:.4f}", f"{half:.4f}", "" if math.isnan(th) else f"{th:.4f}",
                      err, inside))
    print(format_table(table, ("metric", "sim mean", "95% CI +/-", "analytic", "error",
                               "in CI")), file=stream)
    return row
