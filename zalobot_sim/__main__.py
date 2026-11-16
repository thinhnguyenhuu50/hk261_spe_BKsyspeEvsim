"""Command line: ``python -m zalobot_sim {run,demo,validate,sweep} [options]``."""
from __future__ import annotations

import argparse
import json
import logging
import math
import sys
from typing import Any, Dict, List, Optional

from .config import BotConfig
from .engine import quiet_framework_logs
from .model import run as run_bot


def _setup_logging(level: str) -> None:
    """Configure logging; the framework's own end-of-run warning is silenced."""
    logging.basicConfig(level=getattr(logging, level.upper()),
                        format="%(levelname)s %(name)s: %(message)s")
    quiet_framework_logs()


def _config_from_args(args: argparse.Namespace, **extra: Any) -> BotConfig:
    """Build the run config from an optional JSON file plus CLI overrides."""
    cfg = BotConfig.from_json(args.config) if args.config else BotConfig()
    return cfg.with_overrides(arrival_rate=args.lam, llm_slots=args.llm_slots,
                              db_pool=args.db_pool, ingress_capacity=args.ingress_k,
                              horizon=args.horizon, seed=args.seed, **extra)


def _print_report(res: Dict[str, Any]) -> None:
    """Print the end-to-end metrics, per-station table and async counters."""
    e2e = res["end_to_end"]
    cfg = res["config"]
    print(f"\n== Zalo bot on Raspberry Pi 4: lambda={cfg['arrival_rate']} msg/s, "
          f"LLM slots n={cfg['llm_slots']}, DB pool c={cfg['db_pool']}, seed={cfg['seed']}")
    print(f"messages={e2e['messages']} commands={e2e['commands']} "
          f"loss_ratio={e2e['loss_ratio']:.2%} goodput={e2e['goodput']:.3f} replies/s "
          f"ingress_drop={e2e['ingress_drop_ratio']:.2%}")
    print(f"\n{'class':8s} {'n':>6s} {'loss':>7s} {'RT mean':>8s} {'RT p95':>8s}  outcomes")
    for cmd, pc in e2e["per_class"].items():
        print(f"{cmd:8s} {pc['n']:6d} {pc['loss']:7.2%} {_num(pc['rt_mean']):>8s} "
              f"{_num(pc['rt_p95']):>8s}  {pc['outcomes']}")
    print(f"\n{'station':20s} {'model':8s} {'lambda':>7s} {'rho':>6s} {'L':>7s} "
          f"{'W(s)':>7s} {'Wq(s)':>7s} {'P_block':>8s}")
    for name, s in res["stations"].items():
        print(f"{name:20s} {s['kendall']:8s} {s['lam']:7.3f} {s['rho']:6.3f} {s['L']:7.3f} "
              f"{_num(s['W']):>7s} {_num(s['Wq']):>7s} {s['p_block']:8.4f}")
    print(f"\nasync: {res['async']}")
    eng = res["engine"]
    print(f"engine: {eng['events']} events in {eng['wall_time']:.2f}s wall, "
          f"causality violations={eng['causality_violations']}")


def _num(x: float) -> str:
    """Format a float with 3 decimals, or 'nan'."""
    return "nan" if math.isnan(x) else f"{x:.3f}"


def main(argv: Optional[List[str]] = None) -> int:
    """Parse arguments and run the selected command; return the exit code."""
    parser = argparse.ArgumentParser(prog="python -m zalobot_sim",
                                     description="Zalo bot (Raspberry Pi 4) queueing simulator")
    sub = parser.add_subparsers(dest="cmd", required=True)

    for name, help_text in (("run", "one replication, print metrics"),
                            ("demo", "short run with an INFO trace of async operations")):
        p = sub.add_parser(name, help=help_text)
        p.add_argument("--config", help="JSON file with BotConfig fields")
        p.add_argument("--lam", type=float, help="arrival rate (msg/s)")
        p.add_argument("--llm-slots", type=int, help="LLM concurrency n (M/M/n/n)")
        p.add_argument("--db-pool", type=int, help="DB read connections c (M/M/c)")
        p.add_argument("--ingress-k", type=int, help="ingress capacity K (M/M/1/K)")
        p.add_argument("--horizon", type=float, help="arrival horizon (s)")
        p.add_argument("--seed", type=int, help="random seed")
        p.add_argument("--json", help="also write the full result to this JSON file")
        p.add_argument("--log-level", default="WARNING")

    p = sub.add_parser("validate", help="verification against queueing theory + invariants")
    p.add_argument("--reps", type=int, default=3)
    p.add_argument("--jobs", type=int, default=20000, help="arrivals per station run")
    p.add_argument("--workers", type=int, default=None)
    p.add_argument("--out", default="results")

    p = sub.add_parser("sweep", help="factor sweep with replications -> CSV")
    p.add_argument("name", choices=["lambda", "llm", "mix"])
    p.add_argument("--reps", type=int, default=3)
    p.add_argument("--workers", type=int, default=None)
    p.add_argument("--out", default="results")

    args = parser.parse_args(argv)

    if args.cmd in ("run", "demo"):
        if args.cmd == "demo":
            args.horizon = args.horizon or 15.0
            args.lam = args.lam or 2.0
            _setup_logging("INFO")
        else:
            _setup_logging(args.log_level)
        extra = {"warmup": 0.0, "drain": 30.0, "heartbeat": 10.0} if args.cmd == "demo" else {}
        cfg = _config_from_args(args, **extra)
        res = run_bot(cfg)
        _print_report(res)
        if args.json:
            with open(args.json, "w", encoding="utf-8") as fh:
                json.dump(res, fh, indent=2, default=str)
            print(f"saved {args.json}")
        return 0

    _setup_logging("WARNING")
    if args.cmd == "validate":
        from .validate import run_validation
        ok = run_validation(args.reps, args.jobs, args.workers, args.out)
        return 0 if ok else 1
    from .experiments import run_sweep
    run_sweep(args.name, args.reps, args.workers, args.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
