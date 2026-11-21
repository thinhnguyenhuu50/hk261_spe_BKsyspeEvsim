"""Compatibility exports for queue models and event payloads used by Zalo Bot."""
from bkitevsim.models.queueing import (
    INF,
    MM1KStation,
    MM1Station,
    MMcKStation,
    MMcStation,
    MMInfStation,
    MMnnStation,
    QueueEventType,
    QueueJob,
    QueueStationLP,
    QueueStationReply,
    Tally,
    TimeAverage,
)


class Ev:
    """Zalo application's queue events plus its virtual-time LLM timeout."""

    JOB_ARRIVAL = QueueEventType.JOB_ARRIVAL
    SERVICE_DONE = QueueEventType.SERVICE_DONE
    JOB_DONE = QueueEventType.JOB_DONE
    JOB_REJECTED = QueueEventType.JOB_REJECTED
    JOB_CANCEL = QueueEventType.JOB_CANCEL
    LLM_TIMEOUT = "LLM_TIMEOUT"


Job = QueueJob
StationReply = QueueStationReply

__all__ = [
    "Ev",
    "INF",
    "Job",
    "MM1KStation",
    "MM1Station",
    "MMcKStation",
    "MMcStation",
    "MMInfStation",
    "MMnnStation",
    "QueueStationLP",
    "StationReply",
    "Tally",
    "TimeAverage",
]
