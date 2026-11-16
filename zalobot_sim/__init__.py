"""Discrete-event simulator of an asynchronous Zalo group-chat bot on a Raspberry Pi 4.

Built on bkitevsim coroutine LPs. Six stations cover the required queueing
models (M/M/1, M/M/1/K, M/M/inf, M/M/n/n, M/M/c, M/M/c/K); the bot core is an
asyncio application (tasks, futures, gather, virtual-time timeouts).
"""
from .config import BotConfig
from .model import build_model, run, run_model

__all__ = ["BotConfig", "build_model", "run", "run_model"]
