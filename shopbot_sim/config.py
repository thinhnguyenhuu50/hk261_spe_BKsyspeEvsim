"""Parameters of the shop chatbot queueing network (design Tables 2.2 to 2.4)."""
from __future__ import annotations

import math
from dataclasses import asdict, dataclass, replace
from typing import Any, Dict, Optional, Tuple

#: Node names in routing order, with the bkitevsim model used for each node.
NODES: Tuple[str, ...] = ("classifier", "llm", "read", "reply", "write")
NODE_MODELS: Dict[str, str] = {
    "classifier": "M/M/1",
    "llm": "M/M/c",
    "read": "M/M/c",
    "reply": "M/M/inf",
    "write": "M/M/1",
}

#: Response-time thresholds of design section 2.1 (seconds).
DEADLINE_S2 = 3.0
DEADLINE_S3 = 9.0


@dataclass(frozen=True)
class ShopBotConfig:
    """System, workload and run-control parameters of one simulation run.

    Defaults are the design values: service times and server counts from
    Table 2.2, workload from Table 2.3. Times are in seconds.
    """

    # System parameters (Table 2.2): mean service times 1/mu.
    s_classifier: float = 0.02
    s_llm: float = 2.0
    s_read: float = 0.2
    s_reply: float = 0.3
    s_write: float = 0.05
    c_llm: int = 8
    c_read: int = 2
    f: float = 0.01                 # probability that one LLM call fails
    # Workload parameters (Table 2.3): lambda = n_chat * lambda_chat.
    n_chat: int = 50
    lambda_chat: float = 0.1
    q: float = 0.3                  # share of messages that are /ask questions
    p: float = 0.5                  # probability that the LLM asks for data
    # Implementation safeguard, outside the queueing model (None = disabled).
    llm_timeout: Optional[float] = None
    # Run control (doc/experiments.md): warm-up, measured window, drain.
    warmup: float = 1000.0
    window: float = 10000.0
    drain: float = 500.0
    sample_dt: float = 10.0         # heartbeat period of the bot supervisor
    seed: int = 2026

    def __post_init__(self) -> None:
        """Reject parameter values outside the ranges of Tables 2.2 and 2.3."""
        for name in ("s_classifier", "s_llm", "s_read", "s_reply", "s_write",
                     "lambda_chat", "window", "sample_dt"):
            if not getattr(self, name) > 0:
                raise ValueError(f"{name} must be > 0")
        if self.c_llm < 1 or self.c_read < 1 or self.n_chat < 0:
            raise ValueError("server counts must be >= 1 and n_chat >= 0")
        if not (0.0 <= self.q <= 1.0 and 0.0 <= self.p < 1.0 and 0.0 <= self.f < 1.0):
            raise ValueError("need 0 <= q <= 1, 0 <= p < 1 and 0 <= f < 1")
        if self.warmup < 0 or self.drain < 0:
            raise ValueError("warmup and drain must be >= 0")
        if self.llm_timeout is not None and not self.llm_timeout > 0:
            raise ValueError("llm_timeout must be > 0 or None")

    # ----------------------------------------------------------- derived values
    @property
    def lam(self) -> float:
        """Total arrival rate lambda = N_chat * lambda_chat (messages/s)."""
        return self.n_chat * self.lambda_chat

    @property
    def horizon(self) -> float:
        """Virtual time at which the chats stop sending (end of the window)."""
        return self.warmup + self.window

    @property
    def end_time(self) -> float:
        """Virtual time at which the simulation stops (after the drain)."""
        return self.horizon + self.drain

    def mean_service(self, node: str) -> float:
        """Return the mean service time 1/mu of ``node``."""
        return getattr(self, f"s_{node}")

    def servers(self, node: str) -> float:
        """Return the number of servers of ``node`` (``math.inf`` for Reply)."""
        return {"classifier": 1, "llm": self.c_llm, "read": self.c_read,
                "reply": math.inf, "write": 1}[node]

    # ------------------------------------------------------------------ helpers
    def with_lambda(self, lam: float) -> "ShopBotConfig":
        """Return a copy whose arrival rate is ``lam`` (changes N_chat only)."""
        n_chat = round(lam / self.lambda_chat)
        if not math.isclose(n_chat * self.lambda_chat, lam, rel_tol=1e-9, abs_tol=1e-9):
            raise ValueError(f"lambda={lam} is not a multiple of lambda_chat={self.lambda_chat}")
        return replace(self, n_chat=n_chat)

    def with_factor(self, factor: str, level: Any) -> "ShopBotConfig":
        """Return a copy with one factor of Table 2.4 set to ``level``."""
        if factor == "lam":
            return self.with_lambda(level)
        return replace(self, **{factor: level})

    def replace(self, **changes: Any) -> "ShopBotConfig":
        """Return a copy with ``changes`` applied (dataclasses.replace)."""
        return replace(self, **changes)

    def key(self) -> str:
        """Return a short label of the factor values, e.g. ``lam=5,c_llm=8,...``."""
        return (f"lam={self.lam:g},c_llm={self.c_llm},c_read={self.c_read},"
                f"q={self.q:g},p={self.p:g},f={self.f:g}")

    def to_dict(self) -> Dict[str, Any]:
        """Return all fields plus the derived arrival rate."""
        data = asdict(self)
        data["lam"] = self.lam
        return data
