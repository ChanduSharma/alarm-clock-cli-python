"""Background polling thread that watches an AlarmManager and invokes a
callback for each alarm whose time has come.

Deliberately uses wall-clock time (datetime.now(), via
AlarmManager.due_alarms) rather than counting elapsed/monotonic time. Each
poll is one absolute comparison: trigger_at <= now. That's what makes
system sleep/suspend "just work" with zero special-case code -- if the
machine suspends across an alarm's trigger time, the thread is frozen too,
and the first poll after resume sees `now` has already jumped past
`trigger_at`, so the alarm fires immediately (late, but never dropped).
"""
from __future__ import annotations

import threading
from datetime import datetime
from typing import Callable

from .manager import AlarmManager
from .models import Alarm


class AlarmScheduler:
    def __init__(
        self,
        manager: AlarmManager,
        on_fire: Callable[[Alarm], None],
        poll_interval: float = 1.0,
    ) -> None:
        self.manager = manager
        self.on_fire = on_fire
        self.poll_interval = poll_interval
        self._stop_event = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> None:
        self._thread.start()

    def stop(self, timeout: float = 2.0) -> None:
        self._stop_event.set()
        self._thread.join(timeout=timeout)

    def _run(self) -> None:
        while not self._stop_event.is_set():
            now = datetime.now()
            for alarm in self.manager.due_alarms(now=now):
                try:
                    self.on_fire(alarm)
                except Exception:
                    # A misbehaving callback must never kill the polling
                    # thread -- other/future alarms still need to fire.
                    pass
            self._stop_event.wait(self.poll_interval)
