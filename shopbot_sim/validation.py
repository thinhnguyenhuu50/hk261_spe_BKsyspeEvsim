"""Validation: simulated metrics against the analytic Jackson-network values.

Each case runs m independent replications. A design metric passes when the
analytic value lies inside the 95% confidence interval of the simulated mean,
or when the relative error is at most ``REL_TOL`` (hybrid criterion of
``refs/queues_verification_methodology.md``, trap 5). Diagnostic metrics are
printed but do not decide the verdict. Little's law is checked at every node
as a consistency test. Rerun with another ``--seed`` to check seed independence.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any, Dict, List, Optional

from .config import NODES, ShopBotConfig
from .experiments import RESULTS_DIR, format_table, replicate, summarize, write_csv
from .metrics import mean_ci

REL_TOL = 0.05

#: Design metrics (Table 2.1) and routing statistics: they decide the verdict.
VALIDATION_METRICS = (
    "E_R_S2", "E_R_S3", "E_R_S1", "E_T_err", "P_err", "reads_S3",
    "classifier_U", "llm_U", "read_U", "reply_U", "write_U",
)
#: Diagnostics, printed but not judged: the LLM queueing delay is a small
#: difference of two noisy quantities (95% CI about +/-10% with 10 replications).
DIAGNOSTIC_METRICS = ("llm_E_w",)


def validation_cases(base: ShopBotConfig) -> Dict[str, ShopBotConfig]:
    """Return the validation cases: default, light/heavy load, few servers, long loops."""
    return {
        "V1 default": base,
        "V2 light load (lam=2)": base.with_lambda(2),
        "V3 heavy load (lam=6)": base.with_lambda(6),
        "V4 c_LLM=7": base.replace(c_llm=7),
        "V5 p=0.6": base.replace(p=0.6),
    }


def judge(mean: float, half: float, theory: float) -> Dict[str, Any]:
    """Return the relative error and the hybrid pass verdict of one metric."""
    rel = (mean - theory) / theory if theory else math.nan
    inside = not math.isnan(half) and abs(mean - theory) <= half
    passed = inside or (not math.isnan(rel) and abs(rel) <= REL_TOL)
    return {"rel_error": rel, "in_ci": int(inside), "passed": int(passed)}


def little_errors(runs: List[Dict[str, Any]]) -> Dict[str, float]:
    """Return the mean relative gap |E[n] - lambda E[r]| / E[n] per node (Little's law)."""
    gaps = {}
    for node in NODES:
        vals = []
        for r in runs:
            e_n = r[f"{node}_E_n"]
            if e_n > 0:
                vals.append(abs(e_n - r[f"{node}_lam"] * r[f"{node}_E_r"]) / e_n)
        gaps[node] = mean_ci(vals)[0]
    return gaps


def run_validation(base: ShopBotConfig, reps: int = 10, workers: Optional[int] = None,
                   out_dir: Path = RESULTS_DIR) -> bool:
    """Run every validation case, print the comparison and write ``validation.csv``.

    Returns:
        True when every metric of every case passes and all runs pass their checks.
    """
    rows: List[Dict[str, Any]] = []
    all_ok = True
    for name, cfg in validation_cases(base).items():
        print(f"\n== {name}: {cfg.key()} ({reps} replications, window {cfg.window:g} s)")
        runs = replicate(cfg, reps, workers)
        summary = summarize(cfg, runs)
        table = []
        for metric in VALIDATION_METRICS + DIAGNOSTIC_METRICS:
            mean, half, th = (summary[f"{metric}_{k}"] for k in ("mean", "ci", "th"))
            verdict = judge(mean, half, th)
            judged = metric in VALIDATION_METRICS
            if judged:
                all_ok &= bool(verdict["passed"])
            else:
                verdict["passed"] = ""
            rows.append({"case": name, "metric": metric, "role": "design" if judged else "diagnostic",
                         "sim_mean": mean, "ci95": half, "analytic": th, **verdict})
            table.append((metric, f"{mean:.4f}", f"+/-{half:.4f}", f"{th:.4f}",
                          f"{100 * verdict['rel_error']:+.2f}%",
                          "yes" if verdict["in_ci"] else "no",
                          ("PASS" if verdict["passed"] else "FAIL") if judged else "(info)"))
        print(format_table(table, ("metric", "simulation", "95% CI", "analytic", "error",
                                   "in CI", "verdict")))
        little = little_errors(runs)
        checks = all(r["check_ok"] for r in runs)
        violations = sum(r["causality_violations"] for r in runs)
        all_ok &= checks and violations == 0 and max(little.values()) < 0.01
        print("Little's law |E[n] - lam E[r]| / E[n]: "
              + ", ".join(f"{n} {100 * g:.3f}%" for n, g in little.items()))
        print(f"Anti-bugging checks (conservation, bookkeeping): {'PASS' if checks else 'FAIL'};"
              f" causality violations: {violations}")
        for node, gap in little.items():
            rows.append({"case": name, "metric": f"little_{node}", "role": "consistency",
                         "sim_mean": gap, "ci95": math.nan, "analytic": 0.0, "rel_error": math.nan,
                         "in_ci": 0, "passed": int(gap < 0.01)})
    write_csv(Path(out_dir) / "validation.csv", rows)
    print(f"\nValidation {'PASSED' if all_ok else 'FAILED'}; details in {Path(out_dir) / 'validation.csv'}")
    return all_ok
