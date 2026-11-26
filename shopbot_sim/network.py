"""Build and run the shop chatbot queueing network (design Figure 1.1) on bkitevsim.

Only the single-queue models requested by the design are used, straight from
``bkitevsim.models``:

==============  =================  ==========================================
Node            bkitevsim model    Servers / mean service time (Table 2.2)
==============  =================  ==========================================
Classifier      ``MM1Station``     1 server, 0.02 s
LLM             ``MMcStation``     c_LLM = 8 servers, 2 s, error_prob = f
Read Database   ``MMcStation``     c_read = 2 servers, 0.2 s
Reply           ``MMInfStation``   infinite servers, 0.3 s
Write Database  ``MM1Station``     1 server, 0.05 s
==============  =================  ==========================================

Every station answers ``JOB_DONE`` to the bot (``job.reply_to``), which picks
the next node. The structure follows ``create_bksys_network_sim`` of
``scenarios/coroutine_network_sim.py``: create the event loop, create the
LPs, register them and set their event loop.
"""
from __future__ import annotations

import hashlib
from dataclasses import dataclass
from typing import Any, Callable, Dict, List, Optional, Sequence, Tuple

from bkitevsim.models import MM1Station, MMcStation, MMInfStation, QueueStationLP

from .config import NODES, ShopBotConfig
from .engine import ShopEventLoop
from .metrics import run_metrics
from .model import ChatSessionsLP, ShopBotLP

#: LP ids of the simulation (any distinct non-negative integers work).
LP_IDS: Dict[str, int] = {"chats": 1, "bot": 2, "classifier": 11, "llm": 12,
                          "read": 13, "reply": 14, "write": 15}

STATION_NAMES: Dict[str, str] = {"classifier": "Classifier", "llm": "LLM",
                                 "read": "Read Database", "reply": "Reply",
                                 "write": "Write Database"}


def stream_seed(seed: int, name: str) -> int:
    """Derive a reproducible, independent seed for the random stream ``name``."""
    digest = hashlib.sha256(f"{seed}:{name}".encode()).digest()
    return int.from_bytes(digest[:8], "big")


@dataclass
class ShopBotNetwork:
    """A built simulation: the event loop, the two application LPs and the stations."""

    cfg: ShopBotConfig
    loop: ShopEventLoop
    chats: ChatSessionsLP
    bot: ShopBotLP
    stations: Dict[str, QueueStationLP]
    framework_stats: Optional[Dict[str, Any]] = None

    def run(self) -> Dict[str, Any]:
        """Run the simulation to ``end_time`` and return the metrics of the run.

        Raises:
            RuntimeError: If an LP raised an exception during the run.
        """
        self.framework_stats = self.loop.run()
        errors = self.errors()
        if errors:
            raise RuntimeError(f"simulation failed: {errors[0]!r}") from errors[0]
        result = run_metrics(self)
        result["wall_time"] = self.framework_stats["wall_time"]
        return result

    def errors(self) -> List[BaseException]:
        """Return the exceptions recorded by the application LPs."""
        return self.chats.errors + self.bot.errors


def create_shopbot_sim(cfg: ShopBotConfig, trace_keep: int = 0,
                       loop_factory: Optional[Callable[[], Any]] = None,
                       script: Optional[Sequence[Tuple[float, bool]]] = None) -> ShopBotNetwork:
    """Create the shop chatbot simulation for configuration ``cfg``.

    Args:
        cfg: System, workload and run-control parameters.
        trace_keep: Number of delivered events kept in ``loop.trace.trace``.
        loop_factory: asyncio event-loop factory (``None``: platform default).
        script: Optional message trace ``[(t_sent, is_question), ...]`` that
            replaces the Poisson chat sessions (deterministic verification).

    Returns:
        The wired :class:`ShopBotNetwork`, ready to ``run()``.
    """
    loop = ShopEventLoop(end_time=cfg.end_time, trace_keep=trace_keep, loop_factory=loop_factory)
    window = (cfg.warmup, cfg.horizon)

    def options(node: str) -> Dict[str, Any]:
        """Return the statistics window and the private seed of station ``node``."""
        return {"window": window, "seed": stream_seed(cfg.seed, node)}

    stations: Dict[str, QueueStationLP] = {
        "classifier": MM1Station(LP_IDS["classifier"], STATION_NAMES["classifier"],
                                 cfg.s_classifier, **options("classifier")),
        "llm": MMcStation(LP_IDS["llm"], STATION_NAMES["llm"], cfg.c_llm, cfg.s_llm,
                          error_prob=cfg.f, **options("llm")),
        "read": MMcStation(LP_IDS["read"], STATION_NAMES["read"], cfg.c_read, cfg.s_read,
                           **options("read")),
        "reply": MMInfStation(LP_IDS["reply"], STATION_NAMES["reply"], cfg.s_reply,
                              **options("reply")),
        "write": MM1Station(LP_IDS["write"], STATION_NAMES["write"], cfg.s_write,
                            **options("write")),
    }
    assert tuple(stations) == NODES
    bot = ShopBotLP(LP_IDS["bot"], cfg, {n: s.lp_id for n, s in stations.items()},
                    chats_lp=LP_IDS["chats"], seed=stream_seed(cfg.seed, "bot"))
    chats = ChatSessionsLP(LP_IDS["chats"], cfg, bot_lp=LP_IDS["bot"],
                           seed=stream_seed(cfg.seed, "chats"), script=script)
    for lp in (chats, bot, *stations.values()):
        loop.register_lp(lp)
        lp.set_event_loop(loop)
    return ShopBotNetwork(cfg, loop, chats, bot, stations)


def run_once(cfg: ShopBotConfig) -> Dict[str, Any]:
    """Build and run one replication; return its metrics (used by worker processes)."""
    return create_shopbot_sim(cfg).run()
