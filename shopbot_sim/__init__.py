"""Discrete-event simulator of the shop chatbot queueing network (group SPE-TN-001).

Built on bkitevsim: the five nodes are the framework's M/M/1, M/M/c and
M/M/inf stations, driven by two coroutine LPs that communicate only through
non-blocking events. Run ``python -m shopbot_sim --help`` (see MANUAL.md).
"""
from .config import ShopBotConfig
from .network import ShopBotNetwork, create_shopbot_sim, run_once

__all__ = ["ShopBotConfig", "ShopBotNetwork", "create_shopbot_sim", "run_once"]
