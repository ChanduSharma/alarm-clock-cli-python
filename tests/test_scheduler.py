import threading
import time
import unittest
from datetime import datetime, timedelta

from alarm_clock.manager import AlarmManager
from alarm_clock.models import Alarm
from alarm_clock.scheduler import AlarmScheduler


def _insert_overdue_alarm(manager: AlarmManager, label: str, hours_ago: float = 3) -> Alarm:
    """Insert an alarm whose trigger_at is already in the past, simulating
    a machine that just woke from sleep/suspend and missed the alarm time.
    Bypasses parse_time (which only understands times-of-day) so the test
    doesn't depend on wall-clock/midnight edge cases.
    """
    alarm = Alarm(id=1, label=label, trigger_at=datetime.now() - timedelta(hours=hours_ago))
    manager._alarms[alarm.id] = alarm  # white-box: direct store insert
    return alarm


class AlarmSchedulerFiringTests(unittest.TestCase):
    def test_fires_overdue_alarm_immediately_on_first_poll(self) -> None:
        manager = AlarmManager()
        _insert_overdue_alarm(manager, label="wake test")

        fired: list[Alarm] = []
        event = threading.Event()

        def on_fire(alarm: Alarm) -> None:
            fired.append(alarm)
            event.set()

        scheduler = AlarmScheduler(manager, on_fire=on_fire, poll_interval=0.05)
        scheduler.start()
        try:
            triggered = event.wait(timeout=2)
            self.assertTrue(triggered, "on_fire was not called in time")
        finally:
            scheduler.stop(timeout=2)

        self.assertEqual(len(fired), 1)
        self.assertEqual(fired[0].label, "wake test")

    def test_fires_each_due_alarm_exactly_once(self) -> None:
        manager = AlarmManager()
        _insert_overdue_alarm(manager, label="only-once")

        fire_count = 0
        event = threading.Event()

        def on_fire(alarm: Alarm) -> None:
            nonlocal fire_count
            fire_count += 1
            event.set()

        scheduler = AlarmScheduler(manager, on_fire=on_fire, poll_interval=0.05)
        scheduler.start()
        try:
            event.wait(timeout=2)
            time.sleep(0.3)  # let a few more poll cycles pass
        finally:
            scheduler.stop(timeout=2)

        self.assertEqual(fire_count, 1)

    def test_future_alarm_does_not_fire_early(self) -> None:
        manager = AlarmManager()
        alarm = Alarm(id=1, label="future", trigger_at=datetime.now() + timedelta(hours=1))
        manager._alarms[alarm.id] = alarm

        fired: list[Alarm] = []
        scheduler = AlarmScheduler(manager, on_fire=fired.append, poll_interval=0.05)
        scheduler.start()
        try:
            time.sleep(0.3)
        finally:
            scheduler.stop(timeout=2)

        self.assertEqual(fired, [])

    def test_stop_joins_thread_within_timeout(self) -> None:
        manager = AlarmManager()
        scheduler = AlarmScheduler(manager, on_fire=lambda a: None, poll_interval=0.05)
        scheduler.start()
        scheduler.stop(timeout=2)
        self.assertFalse(scheduler._thread.is_alive())

    def test_thread_is_daemon(self) -> None:
        manager = AlarmManager()
        scheduler = AlarmScheduler(manager, on_fire=lambda a: None, poll_interval=0.05)
        self.assertTrue(scheduler._thread.daemon)

    def test_on_fire_exception_does_not_kill_polling_thread(self) -> None:
        manager = AlarmManager()
        _insert_overdue_alarm(manager, label="boom")

        def bad_on_fire(alarm: Alarm) -> None:
            raise RuntimeError("boom")

        scheduler = AlarmScheduler(manager, on_fire=bad_on_fire, poll_interval=0.05)
        scheduler.start()
        try:
            time.sleep(0.2)
            self.assertTrue(scheduler._thread.is_alive())
        finally:
            scheduler.stop(timeout=2)


if __name__ == "__main__":
    unittest.main()
