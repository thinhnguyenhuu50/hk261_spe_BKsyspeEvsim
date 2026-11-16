"""Configuration of one Zalo-bot simulation run.

All times are in seconds of *virtual* (simulated) time. The defaults are the
production baseline: peak hour of a Raspberry Pi 4 bot serving ~30 groups.
"""
from __future__ import annotations

import json
import math
from dataclasses import asdict, dataclass, field, fields, replace
from typing import Any, Dict

COMMANDS = ("chat", "help", "tra", "ask", "tomtat")
"""Message classes: plain chat (log only) and the four bot commands."""


def _default_mix() -> Dict[str, float]:
    """Return the baseline command mix (probabilities sum to 1)."""
    return {"chat": 0.50, "help": 0.05, "tra": 0.25, "ask": 0.15, "tomtat": 0.05}


@dataclass
class BotConfig:
    """Inputs of one simulation run (workload, station parameters, run control)."""

    # Workload: Poisson arrivals of group messages.
    arrival_rate: float = 5.0  # lambda, messages per second (all groups)
    command_mix: Dict[str, float] = field(default_factory=_default_mix)
    n_groups: int = 30

    # Run control.
    horizon: float = 1800.0  # arrivals stop at this time
    warmup: float = 120.0  # statistics ignore [0, warmup)
    drain: float = 300.0  # extra time to let in-flight work finish
    seed: int = 1
    heartbeat: float = 60.0  # bot supervisor period

    # M/M/inf - Zalo platform pushes each message to the webhook.
    platform_delay: float = 0.3

    # M/M/1/K - webhook ingress queue (asyncio.Queue(maxsize=K)) + 1 dispatcher.
    ingress_capacity: int = 20
    ingress_service: float = 0.02

    # M/M/1 - SQLite single writer that logs every message (unbounded queue).
    writer_service: float = 0.025

    # M/M/c - SQLite read-connection pool, FIFO wait for a free connection.
    db_pool: int = 2
    db_service: float = 0.15

    # M/M/n/n - Cloud LLM API slots (non-blocking semaphore, no waiting room).
    llm_slots: int = 4
    llm_service: float = 2.5
    llm_timeout: float = 15.0
    llm_error_prob: float = 0.01

    # M/M/c/K - reply sender workers calling the Zalo send-message API.
    sender_workers: int = 4
    sender_capacity: int = 50
    sender_service: float = 0.2

    def __post_init__(self) -> None:
        """Validate values so that a bad config fails before the run starts."""
        unknown = set(self.command_mix) - set(COMMANDS)
        if unknown:
            raise ValueError(f"unknown commands in command_mix: {sorted(unknown)}")
        total = sum(self.command_mix.values())
        if not math.isclose(total, 1.0, abs_tol=1e-6):
            raise ValueError(f"command_mix must sum to 1, got {total}")
        if self.arrival_rate <= 0:
            raise ValueError("arrival_rate must be > 0")
        if not 0 <= self.warmup < self.horizon:
            raise ValueError("need 0 <= warmup < horizon")
        if not 0 <= self.llm_error_prob < 1:
            raise ValueError("llm_error_prob must be in [0, 1)")
        for name in ("platform_delay", "ingress_service", "writer_service",
                     "db_service", "llm_service", "sender_service", "llm_timeout"):
            if getattr(self, name) <= 0:
                raise ValueError(f"{name} must be > 0")
        if self.ingress_capacity < 1 or self.db_pool < 1 or self.llm_slots < 1:
            raise ValueError("capacities, pool sizes and slots must be >= 1")
        if self.sender_workers < 1 or self.sender_capacity < self.sender_workers:
            raise ValueError("need 1 <= sender_workers <= sender_capacity")

    @property
    def end_time(self) -> float:
        """Return the virtual time at which the event loop stops."""
        return self.horizon + self.drain

    @property
    def llm_share(self) -> float:
        """Return the fraction of messages that need the LLM (/ask + /tomtat)."""
        return self.command_mix.get("ask", 0.0) + self.command_mix.get("tomtat", 0.0)

    def with_overrides(self, **overrides: Any) -> "BotConfig":
        """Return a copy with the given fields replaced (``None`` values are ignored)."""
        return replace(self, **{k: v for k, v in overrides.items() if v is not None})

    def to_dict(self) -> Dict[str, Any]:
        """Return the config as a plain dict (JSON serialisable)."""
        return asdict(self)

    @classmethod
    def from_json(cls, path: str) -> "BotConfig":
        """Load a config from a JSON file; missing keys keep their defaults."""
        with open(path, encoding="utf-8-sig") as fh:  # utf-8-sig: PowerShell BOM
            data = json.load(fh)
        known = {f.name for f in fields(cls)}
        extra = set(data) - known
        if extra:
            raise ValueError(f"unknown config keys: {sorted(extra)}")
        return cls(**data)
