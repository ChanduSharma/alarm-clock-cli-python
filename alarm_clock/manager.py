"""In-memory alarm store: add / list / cancel.

Thread-safe via a single lock, because two threads touch this: the CLI
thread (add/list/cancel) and the scheduler's background thread
(due_alarms). No persistence -- alarms live only for the process lifetime,
per the challenge scope.
"""
from __future__ import annotations

import itertools
import threading
from datetime import datetime

from .models import Alarm, AlarmStatus
from .time_parser import parse_time


class DuplicateAlarmError(ValueError):
    """Raised by add() when a pending alarm already exists at the exact
    same resolved trigger time -- e.g. adding '10:00 PM' and '22:00' is a
    duplicate even though the typed text differs, because both resolve to
    the same absolute datetime.
    """


class AlarmManager:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._alarms: dict[int, Alarm] = {}
        self._ids = itertools.count(1)

    def add(self, time_text: str, label: str = "", now: datetime | None = None) -> Alarm:
        """Parse `time_text` and store a new pending alarm.

        Raises ValueError (propagated from time_parser.parse_time) on an
        unparseable time, or DuplicateAlarmError if a pending alarm
        already exists at the same resolved trigger time. Either way, no
        id is consumed on failure. The duplicate check happens inside the
        same lock as the insert, so two concurrent add() calls for the
        same time can't both slip through.
        """
        trigger_at = parse_time(time_text, now=now)
        with self._lock:
            for existing in self._alarms.values():
                if existing.trigger_at == trigger_at:
                    time_str = trigger_at.strftime("%I:%M %p on %Y-%m-%d")
                    raise DuplicateAlarmError(
                        f"alarm #{existing.id} is already set for {time_str}."
                    )
            alarm_id = next(self._ids)
            alarm = Alarm(id=alarm_id, label=label, trigger_at=trigger_at)
            self._alarms[alarm_id] = alarm
        return alarm

    def find_conflict(self, trigger_at: datetime) -> Alarm | None:
        """The existing pending alarm at this exact trigger time, if any.
        Lets callers (e.g. the CLI) check before doing other work -- like
        asking the user to confirm -- that would be wasted on a duplicate.
        Not a substitute for add()'s own atomic check.
        """
        with self._lock:
            for alarm in self._alarms.values():
                if alarm.trigger_at == trigger_at:
                    return alarm
        return None

    def list(self) -> list[Alarm]:
        """Pending alarms, sorted soonest-first."""
        with self._lock:
            alarms = list(self._alarms.values())
        return sorted(alarms, key=lambda a: a.trigger_at)

    def cancel(self, alarm_id: int) -> bool:
        """Remove an alarm outright. Returns False (no exception) if the
        id doesn't exist.
        """
        with self._lock:
            return self._alarms.pop(alarm_id, None) is not None

    def due_alarms(self, now: datetime | None = None) -> list[Alarm]:
        """Return alarms due at or before `now`, marking them FIRED and
        removing them from the active store so a later call never
        returns the same alarm twice (each alarm fires exactly once).
        """
        if now is None:
            now = datetime.now()
        due: list[Alarm] = []
        with self._lock:
            for alarm_id, alarm in list(self._alarms.items()):
                if alarm.trigger_at <= now:
                    alarm.status = AlarmStatus.FIRED
                    due.append(alarm)
                    del self._alarms[alarm_id]
        return due
