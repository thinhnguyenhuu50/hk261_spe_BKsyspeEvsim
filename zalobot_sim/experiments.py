"""Factor sweeps with independent replications (mean and 95% CI per point).

* ``lambda``: arrival rate 1..35 msg/s for LLM slots n = 4 (baseline) and 8.
* ``llm``: LLM slots n = 2..16 at lambda = 5 (baseline) and 10 msg/s.
* ``mix``: share of LLM commands 0.05..0.40 at the baseline (optional factor).
"""
from __future__ import annotations

import csv
import math
import os
from concurrent.futures import ProcessPoolExecutor
from typing import Any, Dict, Iterable, List, Optional, Tuple

from .config import BotConfig
from .engine import quiet_framework_logs
from .model import run as run_bot
from .stats import mean_ci

RESPONSES = ["loss_ratio", "llm_block", "ingress_drop", "outbox_drop", "goodput",
             "rt_p95_tra", "rt_p95_ask", "rt_mean_tra", "rt_mean_ask",
             "rho_ingress", "rho_writer", "rho_db", "rho_llm", "rho_sender",
             "W_writer", "W_db"]


def flatten(result: Dict[str, Any]) -> Dict[str, float]:
    """Extract the response variables of one run into a flat dict."""
    e2e = result["end_to_end"]
    st = result["stations"]
    pc = e2e["per_class"]
    return {
        "loss_ratio": e2e["loss_ratio"],
        "llm_block": st["llm-api"]["p_block"],
        "ingress_drop": st["ingress-dispatcher"]["p_block"],
        "outbox_drop": st["reply-sender"]["p_block"],
        "goodput": e2e["goodput"],
        "rt_p95_tra": pc["tra"]["rt_p95"],
        "rt_p95_ask": pc["ask"]["rt_p95"],
        "rt_mean_tra": pc["tra"]["rt_mean"],
        "rt_mean_ask": pc["ask"]["rt_mean"],
        "rho_ingress": st["ingress-dispatcher"]["rho"],
        "rho_writer": st["sqlite-writer"]["rho"],
        "rho_db": st["db-read-pool"]["rho"],
        "rho_llm": st["llm-api"]["rho"],
        "rho_sender": st["reply-sender"]["rho"],
        "W_writer": st["sqlite-writer"]["W"],
        "W_db": st["db-read-pool"]["W"],
    }


def _one(cfg: BotConfig) -> Dict[str, float]:
    """Run one replication and return its flattened responses (worker entry point)."""
    return flatten(run_bot(cfg))


def _mix_with_llm_share(share: float) -> Dict[str, float]:
    """Return a command mix with ``share`` of LLM commands (ask:tomtat = 3:1).

    Chat stays at 0.50; the non-LLM commands keep their 1:5 help:tra ratio.
    """
    rest = 0.50 - share
    if rest < 0:
        raise ValueError("LLM share must be <= 0.50")
    return {"chat": 0.50, "help": rest / 6, "tra": rest * 5 / 6,
            "ask": share * 0.75, "tomtat": share * 0.25}


def design(name: str) -> List[Tuple[Dict[str, Any], BotConfig]]:
    """Return the (factor levels, config) points of a named sweep."""
    base = BotConfig(horizon=900.0, warmup=100.0, drain=200.0)
    points: List[Tuple[Dict[str, Any], BotConfig]] = []
    if name == "lambda":
        for n in (4, 8):
            for lam in (1, 2, 5, 10, 15, 20, 25, 30, 35):
                points.append(({"llm_slots": n, "arrival_rate": lam},
                               base.with_overrides(llm_slots=n, arrival_rate=float(lam))))
    elif name == "llm":
        for lam in (5, 10):
            for n in (2, 4, 6, 8, 10, 12, 16):
                points.append(({"arrival_rate": lam, "llm_slots": n},
                               base.with_overrides(llm_slots=n, arrival_rate=float(lam))))
    elif name == "mix":
        for share in (0.05, 0.10, 0.20, 0.30, 0.40):
            points.append(({"llm_share": share},
                           base.with_overrides(command_mix=_mix_with_llm_share(share))))
    else:
        raise ValueError(f"unknown sweep {name!r} (use lambda, llm or mix)")
    return points


def run_sweep(name: str, reps: int = 3, workers: Optional[int] = None,
              out_dir: str = "results") -> str:
    """Run a sweep, print a compact table and write ``<out_dir>/sweep_<name>.csv``."""
    points = design(name)
    jobs = [cfg.with_overrides(seed=r + 1) for _, cfg in points for r in range(reps)]
    with ProcessPoolExecutor(max_workers=workers, initializer=quiet_framework_logs) as pool:
        flat = list(pool.map(_one, jobs))
    rows = []
    for i, (levels, _) in enumerate(points):
        runs = flat[i * reps:(i + 1) * reps]
        row: Dict[str, Any] = dict(levels)
        row["reps"] = reps
        for key in RESPONSES:
            mean, half = mean_ci([r[key] for r in runs])
            row[key] = mean
            row[key + "_ci"] = half
        rows.append(row)
    os.makedirs(out_dir, exist_ok=True)
    path = os.path.join(out_dir, f"sweep_{name}.csv")
    with open(path, "w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    _print_table(rows, list(points[0][0]))
    print(f"saved {path}")
    return path


def _print_table(rows: Iterable[Dict[str, Any]], factors: List[str]) -> None:
    """Print the main responses of each design point."""
    cols = ["loss_ratio", "llm_block", "rt_p95_tra", "rt_p95_ask",
            "rho_writer", "rho_db", "rho_llm", "rho_sender", "ingress_drop"]
    print(" ".join(f"{f:>12s}" for f in factors + cols))
    for row in rows:
        cells = [f"{row[f]:>12g}" for f in factors]
        for c in cols:
            v = row[c]
            cells.append(f"{v:>12.4f}" if not math.isnan(v) else f"{'nan':>12s}")
        print(" ".join(cells))
