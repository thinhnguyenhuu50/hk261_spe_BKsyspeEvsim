"""Metrics of one run (design Table 2.1) and statistics across replications."""
from __future__ import annotations

import math
import statistics
from typing import TYPE_CHECKING, Any, Dict, Iterable, Sequence, Tuple

from bkitevsim.models.statistics import percentile

from .config import NODES
from .model import Outcome

if TYPE_CHECKING:  # pragma: no cover
    from .network import ShopBotNetwork

#: Two-sided 95% Student-t quantiles t_{0.975, df} for df = 1..30.
_T95 = (12.706, 4.303, 3.182, 2.776, 2.571, 2.447, 2.365, 2.306, 2.262, 2.228,
        2.201, 2.179, 2.160, 2.145, 2.131, 2.120, 2.110, 2.101, 2.093, 2.086,
        2.080, 2.074, 2.069, 2.064, 2.060, 2.056, 2.052, 2.048, 2.045, 2.042)


def t95(df: int) -> float:
    """Return t_{0.975, df}; the normal quantile 1.96 beyond df = 30."""
    if df < 1:
        return math.nan
    return _T95[df - 1] if df <= len(_T95) else 1.96


def mean_ci(values: Iterable[float]) -> Tuple[float, float]:
    """Return the mean and the 95% CI half-width of independent replication means."""
    xs = [x for x in values if not math.isnan(x)]
    if not xs:
        return math.nan, math.nan
    mean = statistics.fmean(xs)
    if len(xs) < 2:
        return mean, math.nan
    return mean, t95(len(xs) - 1) * statistics.stdev(xs) / math.sqrt(len(xs))


def _mean(xs: Sequence[float]) -> float:
    """Return the sample mean, NaN for an empty sample."""
    return statistics.fmean(xs) if xs else math.nan


def run_metrics(net: "ShopBotNetwork") -> Dict[str, Any]:
    """Compute the design metrics of one finished run over the window [warmup, horizon).

    Response times use the messages *sent* in the window (all of them finish
    during the drain); utilisations are time averages over the window.
    """
    cfg = net.cfg
    start, stop = cfg.warmup, cfg.horizon
    sent = [m for m in net.chats.messages if start <= m.t_sent < stop]
    questions = [m for m in sent if m.is_question]
    answered = [m for m in questions if m.outcome == Outcome.ANSWERED]
    r_s2 = [m.response_time for m in answered if m.reads == 0]
    r_s3 = [m.response_time for m in answered if m.reads > 0]
    r_s1 = [m.t_stored - m.t_sent for m in sent if m.outcome == Outcome.STORED]
    failed = (Outcome.LLM_ERROR, Outcome.TIMEOUT)
    errors = sorted(m.t_shown for m in net.chats.messages
                    if m.outcome in failed and start <= m.t_shown < stop)
    out: Dict[str, Any] = {
        "messages": len(sent),
        "questions": len(questions),
        "n_S2": len(r_s2),
        "n_S3": len(r_s3),
        "n_err": sum(m.outcome in failed for m in questions),
        "E_R_S1": _mean(r_s1),
        "E_R_S2": _mean(r_s2),
        "E_R_S3": _mean(r_s3),
        "E_R_ask": _mean(r_s2 + r_s3),
        "p95_R_S2": percentile(r_s2, 95),
        "p95_R_S3": percentile(r_s3, 95),
        # Mean time between consecutive error notices shown in the window.
        "E_T_err": (errors[-1] - errors[0]) / (len(errors) - 1) if len(errors) > 1 else math.nan,
        "reads_S3": _mean([m.reads for m in answered if m.reads > 0]),
        "llm_calls_per_question": _mean([m.llm_calls for m in questions]),
    }
    if questions:
        out["P_S2"] = len(r_s2) / len(questions)
        out["P_S3"] = len(r_s3) / len(questions)
        out["P_err"] = out["n_err"] / len(questions)
    else:
        out["P_S2"] = out["P_S3"] = out["P_err"] = math.nan
    for node, station in net.stations.items():
        s = station.summary()
        for key in ("lam", "U", "E_n", "E_nq", "E_r", "E_w"):
            out[f"{node}_{key}"] = s[key]
    out.update(verification_checks(net))
    return out


def verification_checks(net: "ShopBotNetwork") -> Dict[str, Any]:
    """Return anti-bugging checks of one run (conservation, causality, bookkeeping).

    * every message sent was classified once and stored once;
    * every question got exactly one reply (answer or error notice);
    * per station: arrivals = completed + cancelled + still in system, and no
      job was rejected (all capacities are infinite);
    * station work equals the work recorded on the messages (LLM calls, reads);
    * the bot's outstanding jobs equal the jobs left in each station;
    * delivered timestamps never decrease.
    """
    msgs = net.chats.messages
    questions = [m for m in msgs if m.is_question]
    st = {n: net.stations[n].summary() for n in NODES}
    cancelled = sum(m.outcome == Outcome.CANCELLED for m in msgs)
    unfinished = sum(m.outcome == Outcome.PENDING or math.isnan(m.t_stored) for m in msgs)
    station_ok = all(
        s["total_arrivals"] == s["completed"] + s["cancelled"] + s["in_system_end"]
        and s["total_rejected"] == 0 for s in st.values())
    bot = net.bot
    flows_ok = (
        st["classifier"]["total_arrivals"] == len(msgs)
        and st["write"]["completed"] == sum(not math.isnan(m.t_stored) for m in msgs)
        and st["llm"]["completed"] == sum(m.llm_calls for m in questions)
        - bot.lifecycle["timeouts"]
        and st["read"]["completed"] == sum(m.reads for m in questions)
        and st["reply"]["completed"] == sum(not math.isnan(m.t_shown) for m in questions)
        and st["llm"]["failed"] == bot.lifecycle["llm_errors"]
    )
    outstanding_ok = all(bot.outstanding[n] == st[n]["in_system_end"] for n in NODES)
    trace = net.loop.trace
    return {
        "unfinished": unfinished,
        "cancelled": cancelled,
        "causality_violations": trace.violations,
        "events": trace.events,
        "check_ok": (station_ok and flows_ok and outstanding_ok and trace.violations == 0
                     and not net.errors() and unfinished == cancelled),
        "check_station": station_ok,
        "check_flows": flows_ok,
        "check_outstanding": outstanding_ok,
    }
