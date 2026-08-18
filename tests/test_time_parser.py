import unittest
from datetime import datetime, timedelta

from alarm_clock.time_parser import format_delta, format_duration, parse_time


class ParseTimeValidCases(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 8, 18, 9, 24, 0)  # 9:24 AM

    def test_24h_basic_rolls_to_tomorrow(self) -> None:
        # 09:00 has already passed relative to 09:24.
        result = parse_time("09:00", now=self.now)
        self.assertEqual(result, datetime(2026, 8, 19, 9, 0))

    def test_24h_future_today(self) -> None:
        result = parse_time("23:59", now=self.now)
        self.assertEqual(result, datetime(2026, 8, 18, 23, 59))

    def test_24h_midnight_rolls_to_tomorrow(self) -> None:
        result = parse_time("0:00", now=self.now)
        self.assertEqual(result, datetime(2026, 8, 19, 0, 0))

    def test_12h_am(self) -> None:
        result = parse_time("7:30 AM", now=self.now)
        self.assertEqual(result, datetime(2026, 8, 19, 7, 30))

    def test_12h_am_no_space_lowercase(self) -> None:
        result = parse_time("7:30am", now=self.now)
        self.assertEqual(result, datetime(2026, 8, 19, 7, 30))

    def test_12h_noon(self) -> None:
        result = parse_time("12:00 PM", now=self.now)
        self.assertEqual(result, datetime(2026, 8, 18, 12, 0))

    def test_12h_midnight(self) -> None:
        result = parse_time("12:00 AM", now=self.now)
        self.assertEqual(result, datetime(2026, 8, 19, 0, 0))

    def test_12h_hour_only_no_minutes(self) -> None:
        result = parse_time("7am", now=self.now)
        self.assertEqual(result, datetime(2026, 8, 19, 7, 0))

    def test_12h_single_digit_minute(self) -> None:
        result = parse_time("7:5 AM", now=self.now)
        self.assertEqual(result, datetime(2026, 8, 19, 7, 5))

    def test_24h_single_digit_minute(self) -> None:
        result = parse_time("7:5", now=self.now)
        self.assertEqual(result, datetime(2026, 8, 19, 7, 5))

    def test_rolls_to_tomorrow_when_time_already_passed(self) -> None:
        result = parse_time("9:00 AM", now=self.now)  # 9:00 < 9:24
        self.assertEqual(result.date(), (self.now + timedelta(days=1)).date())

    def test_stays_today_when_time_still_ahead(self) -> None:
        # This is the "9:35 AM typed at 9:24 AM" case from the spec: not
        # an error, and not a tomorrow-rollover -- it's later today.
        result = parse_time("9:35 AM", now=self.now)
        self.assertEqual(result.date(), self.now.date())
        self.assertEqual(result, datetime(2026, 8, 18, 9, 35))

    def test_whitespace_tolerance(self) -> None:
        result = parse_time("  7:30 am  ", now=self.now)
        self.assertEqual(result, datetime(2026, 8, 19, 7, 30))


class ParseTimeInvalidCases(unittest.TestCase):
    def setUp(self) -> None:
        self.now = datetime(2026, 8, 18, 9, 24, 0)

    def test_empty_string(self) -> None:
        with self.assertRaises(ValueError):
            parse_time("", now=self.now)

    def test_whitespace_only(self) -> None:
        with self.assertRaises(ValueError):
            parse_time("   ", now=self.now)

    def test_garbage_text(self) -> None:
        with self.assertRaises(ValueError):
            parse_time("not a time", now=self.now)

    def test_invalid_hour_24h(self) -> None:
        with self.assertRaises(ValueError):
            parse_time("25:00", now=self.now)

    def test_invalid_minute(self) -> None:
        with self.assertRaises(ValueError):
            parse_time("7:61", now=self.now)

    def test_hour_13_with_meridiem_is_invalid(self) -> None:
        # 13 is not a valid 12-hour-clock hour, even with AM/PM present.
        with self.assertRaises(ValueError):
            parse_time("13:00 PM", now=self.now)

    def test_hour_0_with_meridiem_is_invalid(self) -> None:
        with self.assertRaises(ValueError):
            parse_time("0:00 AM", now=self.now)


class FormatDurationAndDeltaTests(unittest.TestCase):
    def test_minutes_only(self) -> None:
        now = datetime(2026, 8, 18, 9, 24)
        target = datetime(2026, 8, 18, 9, 35)
        self.assertEqual(format_delta(now, target), "in 11m")

    def test_hours_and_minutes(self) -> None:
        now = datetime(2026, 8, 18, 9, 24)
        target = datetime(2026, 8, 19, 7, 30)
        self.assertEqual(format_delta(now, target), "in 22h 6m")

    def test_whole_hours_no_minutes(self) -> None:
        now = datetime(2026, 8, 18, 9, 0)
        target = datetime(2026, 8, 18, 12, 0)
        self.assertEqual(format_delta(now, target), "in 3h")

    def test_less_than_a_minute(self) -> None:
        now = datetime(2026, 8, 18, 9, 24, 0)
        target = datetime(2026, 8, 18, 9, 24, 30)
        self.assertEqual(format_duration(target - now), "less than a minute")


if __name__ == "__main__":
    unittest.main()
