"""Command line of the shop chatbot simulator: ``python -m shopbot_sim <command>``.

Commands:
    demo         short run that logs the asynchronous message flow
    run          one configuration, m replications, simulation vs analytic
    analytic     analytic (Jackson network) values only, no simulation
    validate     validation cases V1-V5 (simulation vs analytic)
    experiments  experiments E1-E6 and the warm-up study -> results/*.csv
    plots        figures from results/*.csv -> doc/figures/*.png (needs matplotlib)
"""
from __future__ import annotations

import argparse
import logging
import sys
from typing import List, Optional

from . import analytic
from .config import ShopBotConfig
from .engine import quiet_framework_logs


def add_config_args(parser: argparse.ArgumentParser) -> None:
    """Add the factor and run-control options shared by several commands."""
    g = parser.add_argument_group("parameters (defaults: design Tables 2.2 and 2.3)")
    g.add_argument("--lam", type=float, help="total arrival rate lambda (msg/s), sets N_chat")
    g.add_argument("--n-chat", type=int, help="number of active chats (default 50)")
    g.add_argument("--c-llm", type=int, help="LLM servers c_LLM (default 8)")
    g.add_argument("--c-read", type=int, help="Read Database servers c_read (default 2)")
    g.add_argument("--q", type=float, help="share of /ask questions (default 0.3)")
    g.add_argument("--p", type=float, help="probability of a database read (default 0.5)")
    g.add_argument("--f", type=float, help="probability that an LLM call fails (default 0.01)")
    g.add_argument("--llm-timeout", type=float, help="LLM call timeout in virtual s (default off)")
    g.add_argument("--warmup", type=float, help="warm-up period in s (default 1000)")
    g.add_argument("--window", type=float, help="measured window in s (default 10000)")
    g.add_argument("--drain", type=float, help="drain period in s (default 500)")
    g.add_argument("--seed", type=int, help="base seed of replication 0 (default 2026)")


def config_from_args(args: argparse.Namespace) -> ShopBotConfig:
    """Build a configuration from the parsed command-line options."""
    names = ("n_chat", "c_llm", "c_read", "q", "p", "f", "llm_timeout", "warmup",
             "window", "drain", "seed")
    changes = {n: getattr(args, n) for n in names if getattr(args, n, None) is not None}
    cfg = ShopBotConfig(**changes)
    if getattr(args, "lam", None) is not None:
        cfg = cfg.with_lambda(args.lam)
    return cfg


def cmd_demo(args: argparse.Namespace) -> int:
    """Run a short simulation with the asynchronous message flow logged."""
    from .network import create_shopbot_sim

    logging.basicConfig(level=logging.INFO, format="%(message)s", stream=sys.stdout)
    quiet_framework_logs()
    cfg = config_from_args(args)
    cfg = cfg.replace(n_chat=args.chats, warmup=0.0, window=args.duration, drain=60.0)
    print(f"Demo: {cfg.n_chat} chats (lambda={cfg.lam:g} msg/s), messages for {cfg.window:g} s, "
          f"then {cfg.drain:g} s drain; all times are virtual seconds\n")
    net = create_shopbot_sim(cfg, trace_keep=12)
    result = net.run()
    logging.getLogger().setLevel(logging.WARNING)
    print("\nFirst delivered events (causality trace):")
    for ev in net.loop.trace.trace:
        print(f"  t={ev.timestamp:8.3f}  LP {ev.sender_id:>2} -> LP {ev.receiver_id:>2}  {ev.event_type}")
    shown = [m for m in net.chats.messages if m.is_question]
    print(f"\n{len(net.chats.messages)} messages, {len(shown)} questions; "
          f"bot task lifecycle: {net.bot.lifecycle}")
    print(f"events={result['events']}, causality violations={result['causality_violations']}, "
          f"checks {'PASS' if result['check_ok'] else 'FAIL'}, wall time {result['wall_time']:.2f} s")
    return 0 if result["check_ok"] else 1


def cmd_run(args: argparse.Namespace) -> int:
    """Run one configuration with replications and print simulation vs analytic."""
    from .experiments import DESIGN_METRICS, SUMMARY_METRICS, print_summary, replicate

    cfg = config_from_args(args)
    print(f"{cfg.key()} | {args.reps} replications | window {cfg.window:g} s "
          f"after {cfg.warmup:g} s warm-up")
    runs = replicate(cfg, args.reps, args.workers)
    row = print_summary(cfg, runs, SUMMARY_METRICS if args.all else DESIGN_METRICS)
    print(f"meets deadlines (CI upper bounds, all U < 1): {bool(row['meets_deadlines'])}; "
          f"bottleneck: {row['bottleneck']}; anti-bugging checks: "
          f"{'PASS' if row['checks_ok'] else 'FAIL'}")
    return 0


def cmd_analytic(args: argparse.Namespace) -> int:
    """Print the analytic values of one configuration."""
    from .experiments import format_table

    cfg = config_from_args(args)
    th = analytic.analyze(cfg)
    print(cfg.key())
    rows = [(n, f"{m['lam']:.4f}", f"{m['U']:.4f}", f"{m['E_n']:.4f}", f"{m['E_r']:.4f}",
             f"{m['E_w']:.4f}") for n, m in th["nodes"].items()]
    print(format_table(rows, ("node", "lambda_i", "U (reply: E[n])", "E[n]", "E[r]", "E[w]")))
    for key in ("E_R_S1", "E_R_S2", "E_R_S3", "E_R_ask", "E_T_err", "P_S2", "P_S3", "P_err",
                "reads_S3", "min_R_S2", "min_R_S3"):
        print(f"{key:>10} = {th[key]:.4f}")
    print(f"stable={th['stable']}, meets deadlines={th['meets_deadlines']}, "
          f"bottleneck={th['bottleneck']}")
    print(f"lambda_max = {analytic.lambda_max(cfg):.4f} msg/s; U = 1 at lambda = "
          + ", ".join(f"{n} {v:.2f}" for n, v in analytic.stability_limit(cfg).items()))
    return 0


def cmd_validate(args: argparse.Namespace) -> int:
    """Run the validation cases V1-V5."""
    from .validation import run_validation

    return 0 if run_validation(config_from_args(args), reps=args.reps, workers=args.workers) else 1


def cmd_experiments(args: argparse.Namespace) -> int:
    """Run experiments E1-E6 and the warm-up study."""
    from .experiments import RESULTS_DIR, run_experiments

    cfg = config_from_args(args)
    if args.quick:  # smoke test: short runs, written apart from the real results
        run_experiments(cfg.replace(warmup=500.0, window=2000.0, drain=300.0), reps=3,
                        factorial_reps=2, workers=args.workers, out_dir=RESULTS_DIR / "quick",
                        warmup_reps=3, warmup_window=2000.0)
    else:
        run_experiments(cfg, reps=args.reps, factorial_reps=args.factorial_reps,
                        workers=args.workers)
    return 0


def cmd_plots(args: argparse.Namespace) -> int:
    """Draw the figures of doc/ from the CSV files in results/."""
    try:
        from .plots import make_all
    except ImportError as exc:
        print(f"plots need matplotlib ({exc}); install it with: python -m pip install matplotlib")
        return 1
    make_all()
    return 0


def build_parser() -> argparse.ArgumentParser:
    """Return the argument parser with one sub-command per task."""
    parser = argparse.ArgumentParser(prog="python -m shopbot_sim",
                                     description="Shop chatbot queueing-network simulator "
                                                 "(bkitevsim, group SPE-TN-001)")
    sub = parser.add_subparsers(dest="command", required=True)

    p = sub.add_parser("demo", help="short run that logs the asynchronous message flow")
    add_config_args(p)
    p.add_argument("--chats", type=int, default=10, help="number of chats (default 10)")
    p.add_argument("--duration", type=float, default=20.0, help="sending period in s (default 20)")
    p.set_defaults(func=cmd_demo)

    p = sub.add_parser("run", help="one configuration: replications vs analytic values")
    add_config_args(p)
    p.add_argument("--reps", type=int, default=10, help="replications (default 10)")
    p.add_argument("--workers", type=int, help="worker processes (default: CPUs - 1)")
    p.add_argument("--all", action="store_true", help="print every metric, not only the design ones")
    p.set_defaults(func=cmd_run)

    p = sub.add_parser("analytic", help="analytic values of one configuration")
    add_config_args(p)
    p.set_defaults(func=cmd_analytic)

    p = sub.add_parser("validate", help="validation cases V1-V5 (simulation vs analytic)")
    add_config_args(p)
    p.add_argument("--reps", type=int, default=10, help="replications per case (default 10)")
    p.add_argument("--workers", type=int, help="worker processes (default: CPUs - 1)")
    p.set_defaults(func=cmd_validate)

    p = sub.add_parser("experiments", help="experiments E1-E6 -> results/*.csv")
    add_config_args(p)
    p.add_argument("--reps", type=int, default=10, help="replications for E1-E5 (default 10)")
    p.add_argument("--factorial-reps", type=int, default=5, help="replications for E6 (default 5)")
    p.add_argument("--workers", type=int, help="worker processes (default: CPUs - 1)")
    p.add_argument("--quick", action="store_true",
                   help="smoke test: short runs, 3 replications, output in results/quick")
    p.set_defaults(func=cmd_experiments)

    p = sub.add_parser("plots", help="figures -> doc/figures/*.png (needs matplotlib)")
    p.set_defaults(func=cmd_plots)
    return parser


def main(argv: Optional[List[str]] = None) -> int:
    """Parse the command line and run the selected command."""
    args = build_parser().parse_args(argv)
    try:
        return args.func(args)
    except ValueError as exc:  # invalid parameter values
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    sys.exit(main())
