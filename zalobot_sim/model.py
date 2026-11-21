"""Wire the Zalo-bot queueing network and run it.

Message path (LP ids in brackets)::

    groups[1] -> platform[10] M/M/inf -> ingress[20] M/M/1/K -> bot[30]
    bot -> writer[40] M/M/1            (every message, fire-and-forget)
    bot -> db[50] M/M/c -> bot         (/tra, /tomtat x2 via gather)
    bot -> llm[60] M/M/n/n -> bot      (/ask, /tomtat; blocked -> fallback)
    bot -> sender[70] M/M/c/K -> groups (every command reply)
"""
from __future__ import annotations

import logging
from dataclasses import dataclass
from typing import Any, Dict, List

from .bot import BotMetrics, ZaloBotCoreLP, ZaloGroupsLP
from .config import BotConfig
from .engine import SimEventLoop
from bkitevsim.models.queueing import (
    MM1KStation,
    MM1Station,
    MMcKStation,
    MMcStation,
    MMInfStation,
    MMnnStation,
    QueueStationLP,
)

logger = logging.getLogger(__name__)

GROUPS, PLATFORM, INGRESS, BOT, WRITER, DB, LLM, SENDER = 1, 10, 20, 30, 40, 50, 60, 70


@dataclass
class BotModel:
    """Handles to the event loop and all LPs of one run."""

    cfg: BotConfig
    loop: SimEventLoop
    groups: ZaloGroupsLP
    bot: ZaloBotCoreLP
    stations: List[QueueStationLP]
    metrics: BotMetrics


def build_model(cfg: BotConfig) -> BotModel:
    """Create the event loop, the eight LPs and their connections."""
    window = (cfg.warmup, cfg.horizon)
    seed = cfg.seed * 1000
    loop = SimEventLoop(end_time=cfg.end_time)
    metrics = BotMetrics(window)
    groups = ZaloGroupsLP(GROUPS, cfg, PLATFORM, metrics, seed=seed + GROUPS)
    platform = MMInfStation(PLATFORM, "zalo-platform", cfg.platform_delay,
                            window=window, seed=seed + PLATFORM, forward_to=INGRESS)
    ingress = MM1KStation(INGRESS, "ingress-dispatcher", cfg.ingress_capacity,
                          cfg.ingress_service, window=window, seed=seed + INGRESS,
                          downstream=BOT, reject_to=GROUPS)
    writer = MM1Station(WRITER, "sqlite-writer", cfg.writer_service,
                        window=window, seed=seed + WRITER)
    db = MMcStation(DB, "db-read-pool", cfg.db_pool, cfg.db_service,
                    window=window, seed=seed + DB)
    llm = MMnnStation(LLM, "llm-api", cfg.llm_slots, cfg.llm_service, window=window,
                      seed=seed + LLM, error_prob=cfg.llm_error_prob)
    sender = MMcKStation(SENDER, "reply-sender", cfg.sender_workers, cfg.sender_capacity,
                         cfg.sender_service, window=window, seed=seed + SENDER,
                         downstream=GROUPS, reject_to=GROUPS)
    bot = ZaloBotCoreLP(BOT, cfg, WRITER, DB, LLM, SENDER)
    stations = [platform, ingress, writer, db, llm, sender]
    for lp in [groups, bot, *stations]:
        loop.register_lp(lp)
        lp.set_event_loop(loop)
    return BotModel(cfg, loop, groups, bot, stations, metrics)


def run_model(model: BotModel) -> Dict[str, Any]:
    """Run a built model to completion and return its result dict."""
    loop_stats = model.loop.run()
    return {
        "config": model.cfg.to_dict(),
        "end_to_end": model.metrics.summary(),
        "stations": {st.name: st.summary() for st in model.stations},
        "async": model.bot.summary(),
        "engine": {
            "events": loop_stats["events_processed"],
            "wall_time": loop_stats["wall_time"],
            "final_time": model.loop.current_time,
            "settle_spins": loop_stats.get("settle_spins", 0),
            "dropped_after_end": loop_stats.get("dropped_after_end", 0),
            "causality_violations": model.loop.trace.violations,
            "bucket_width": model.loop.bucket_width,
        },
    }


def run(cfg: BotConfig) -> Dict[str, Any]:
    """Build and run one replication of the bot model."""
    return run_model(build_model(cfg))
