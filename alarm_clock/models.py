"""Data model for alarms. No behavior lives here on purpose -- just shape."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from enum import Enum, auto


class AlarmStatus(Enum):
    PENDING = auto()
    FIRED = auto()


@dataclass
class Alarm:
    id: int
    label: str
    trigger_at: datetime
    status: AlarmStatus = AlarmStatus.PENDING
