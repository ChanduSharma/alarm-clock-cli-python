import unittest
from datetime import datetime, timedelta

from alarm_clock.manager import AlarmManager, DuplicateAlarmError
from alarm_clock.models import AlarmStatus


class AlarmManagerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manager = AlarmManager()
        self.now = datetime(2026, 8, 18, 9, 24)

    def test_add_returns_alarm_with_incrementing_ids(self) -> None:
        a1 = self.manager.add("9:35 AM", label="first", now=self.now)
        a2 = self.manager.add("10:00 AM", label="second", now=self.now)
        self.assertEqual(a1.id, 1)
        self.assertEqual(a2.id, 2)

    def test_add_stores_label_and_pending_status(self) -> None:
        alarm = self.manager.add("9:35 AM", label="wake up", now=self.now)
        self.assertEqual(alarm.label, "wake up")
        self.assertEqual(alarm.status, AlarmStatus.PENDING)

    def test_add_defaults_label_to_empty_string(self) -> None:
        alarm = self.manager.add("9:35 AM", now=self.now)
        self.assertEqual(alarm.label, "")

    def test_list_sorted_by_trigger_time(self) -> None:
        self.manager.add("11:00 AM", now=self.now)
        self.manager.add("9:35 AM", now=self.now)
        alarms = self.manager.list()
        self.assertEqual([a.trigger_at.hour for a in alarms], [9, 11])

    def test_list_empty_initially(self) -> None:
        self.assertEqual(self.manager.list(), [])

    def test_cancel_existing_removes_it(self) -> None:
        alarm = self.manager.add("9:35 AM", now=self.now)
        self.assertTrue(self.manager.cancel(alarm.id))
        self.assertEqual(self.manager.list(), [])

    def test_cancel_unknown_id_returns_false_no_exception(self) -> None:
        self.assertFalse(self.manager.cancel(999))

    def test_cancel_twice_second_call_returns_false(self) -> None:
        alarm = self.manager.add("9:35 AM", now=self.now)
        self.assertTrue(self.manager.cancel(alarm.id))
        self.assertFalse(self.manager.cancel(alarm.id))

    def test_add_invalid_time_raises_value_error(self) -> None:
        with self.assertRaises(ValueError):
            self.manager.add("not a time", now=self.now)

    def test_add_invalid_time_does_not_consume_an_id(self) -> None:
        with self.assertRaises(ValueError):
            self.manager.add("garbage", now=self.now)
        alarm = self.manager.add("9:35 AM", now=self.now)
        self.assertEqual(alarm.id, 1)

    def test_due_alarms_empty_when_nothing_due_yet(self) -> None:
        self.manager.add("9:35 AM", now=self.now)  # in the future relative to self.now
        self.assertEqual(self.manager.due_alarms(now=self.now), [])

    def test_due_alarms_returns_alarm_once_time_passes(self) -> None:
        alarm = self.manager.add("9:35 AM", now=self.now)
        later = alarm.trigger_at + timedelta(minutes=1)
        due = self.manager.due_alarms(now=later)
        self.assertEqual(len(due), 1)
        self.assertEqual(due[0].id, alarm.id)
        self.assertEqual(due[0].status, AlarmStatus.FIRED)

    def test_due_alarms_fires_each_alarm_exactly_once(self) -> None:
        alarm = self.manager.add("9:35 AM", now=self.now)
        later = alarm.trigger_at + timedelta(minutes=1)
        first = self.manager.due_alarms(now=later)
        second = self.manager.due_alarms(now=later)
        self.assertEqual(len(first), 1)
        self.assertEqual(second, [])

    def test_fired_alarm_no_longer_appears_in_list(self) -> None:
        alarm = self.manager.add("9:35 AM", now=self.now)
        later = alarm.trigger_at + timedelta(minutes=1)
        self.manager.due_alarms(now=later)
        self.assertEqual(self.manager.list(), [])

    def test_due_alarms_at_exact_trigger_instant_fires(self) -> None:
        alarm = self.manager.add("9:35 AM", now=self.now)
        due = self.manager.due_alarms(now=alarm.trigger_at)
        self.assertEqual(len(due), 1)

    def test_due_alarms_only_fires_alarms_that_are_due(self) -> None:
        soon = self.manager.add("9:35 AM", now=self.now)
        later_alarm = self.manager.add("11:00 AM", now=self.now)
        due = self.manager.due_alarms(now=soon.trigger_at + timedelta(minutes=1))
        self.assertEqual([a.id for a in due], [soon.id])
        remaining = self.manager.list()
        self.assertEqual([a.id for a in remaining], [later_alarm.id])


class AlarmManagerDuplicateTests(unittest.TestCase):
    def setUp(self) -> None:
        self.manager = AlarmManager()
        self.now = datetime(2026, 8, 18, 9, 24)

    def test_add_exact_same_text_twice_raises(self) -> None:
        self.manager.add("10:00 PM", now=self.now)
        with self.assertRaises(DuplicateAlarmError):
            self.manager.add("10:00 PM", now=self.now)

    def test_add_duplicate_across_12h_and_24h_formats_raises(self) -> None:
        # "10:00 PM" and "22:00" are different text but the same absolute
        # trigger_at -- must be caught as the same duplicate.
        self.manager.add("10:00 PM", now=self.now)
        with self.assertRaises(DuplicateAlarmError):
            self.manager.add("22:00", now=self.now)

    def test_duplicate_error_names_the_conflicting_alarm(self) -> None:
        first = self.manager.add("10:00 PM", now=self.now)
        with self.assertRaises(DuplicateAlarmError) as ctx:
            self.manager.add("22:00", now=self.now)
        self.assertIn(f"#{first.id}", str(ctx.exception))

    def test_duplicate_rejection_does_not_consume_an_id(self) -> None:
        self.manager.add("10:00 PM", now=self.now)  # id 1
        with self.assertRaises(DuplicateAlarmError):
            self.manager.add("22:00", now=self.now)
        third = self.manager.add("11:00 PM", now=self.now)
        self.assertEqual(third.id, 2)

    def test_different_times_are_not_duplicates(self) -> None:
        self.manager.add("10:00 PM", now=self.now)
        alarm = self.manager.add("10:01 PM", now=self.now)
        self.assertIsNotNone(alarm)

    def test_cancel_then_readd_same_time_is_allowed(self) -> None:
        first = self.manager.add("10:00 PM", now=self.now)
        self.manager.cancel(first.id)
        second = self.manager.add("10:00 PM", now=self.now)  # no longer a duplicate
        self.assertIsNotNone(second)

    def test_find_conflict_returns_none_when_no_conflict(self) -> None:
        self.assertIsNone(self.manager.find_conflict(self.now))

    def test_find_conflict_returns_the_existing_alarm(self) -> None:
        alarm = self.manager.add("10:00 PM", now=self.now)
        conflict = self.manager.find_conflict(alarm.trigger_at)
        self.assertEqual(conflict.id, alarm.id)


if __name__ == "__main__":
    unittest.main()
