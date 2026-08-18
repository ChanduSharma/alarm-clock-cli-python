import io
import time
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timedelta
from unittest.mock import patch

from alarm_clock.cli import Cli, _split_time_and_label
from alarm_clock.manager import AlarmManager
from alarm_clock.models import Alarm


def _insert_overdue_alarm(manager: AlarmManager, label: str, hours_ago: float = 3) -> Alarm:
    """White-box insert of an already-due alarm, so a test can make it
    fire almost immediately without waiting on real time-of-day parsing.
    """
    alarm = Alarm(id=1, label=label, trigger_at=datetime.now() - timedelta(hours=hours_ago))
    manager._alarms[alarm.id] = alarm
    return alarm


def run_cli_with_inputs(inputs: list[str]) -> tuple[str, AlarmManager]:
    """Drive a fresh Cli through a scripted list of typed lines, capturing
    everything printed to stdout. Uses a short poll_interval so any
    scheduler activity during the test stays fast.
    """
    manager = AlarmManager()
    cli = Cli(manager, poll_interval=0.05)
    output = io.StringIO()
    inputs_iter = iter(inputs)

    def fake_input(prompt: str = "") -> str:
        # Real input() writes its prompt to stdout before reading; our
        # mock must do the same so tests can assert on prompt text.
        print(prompt, end="")
        try:
            return next(inputs_iter)
        except StopIteration:
            raise EOFError

    with patch("builtins.input", side_effect=fake_input), redirect_stdout(output):
        cli.run()
    return output.getvalue(), manager


class SplitTimeAndLabelTests(unittest.TestCase):
    def test_time_with_meridiem_and_label(self) -> None:
        self.assertEqual(_split_time_and_label("7:30 AM Wake up"), ("7:30 AM", "Wake up"))

    def test_single_digit_minute_with_meridiem(self) -> None:
        self.assertEqual(_split_time_and_label("7:5am wake up"), ("7:5 am", "wake up"))

    def test_single_digit_minute_24h(self) -> None:
        self.assertEqual(_split_time_and_label("7:5 wake up"), ("7:5", "wake up"))

    def test_time_no_space_before_meridiem(self) -> None:
        self.assertEqual(_split_time_and_label("7:30am wake up"), ("7:30 am", "wake up"))

    def test_24h_time_with_label(self) -> None:
        self.assertEqual(_split_time_and_label("19:45 Team standup"), ("19:45", "Team standup"))

    def test_time_only_no_label(self) -> None:
        self.assertEqual(_split_time_and_label("7:30 AM"), ("7:30 AM", ""))

    def test_hour_only_with_meridiem(self) -> None:
        self.assertEqual(_split_time_and_label("7am"), ("7 am", ""))

    def test_empty_input(self) -> None:
        self.assertEqual(_split_time_and_label(""), ("", ""))


class CliScriptedSessionTests(unittest.TestCase):
    def test_add_confirm_list_cancel_list(self) -> None:
        output, manager = run_cli_with_inputs([
            "add 9:35 AM test alarm",
            "y",
            "list",
            "cancel 1",
            "list",
            "exit",
        ])
        self.assertIn("Added alarm #1", output)
        self.assertIn("test alarm", output)
        self.assertIn("Cancelled alarm #1", output)
        self.assertIn("No alarms set.", output)
        self.assertEqual(manager.list(), [])

    def test_add_declined_confirmation_is_not_added(self) -> None:
        output, manager = run_cli_with_inputs([
            "add 9:35 AM test",
            "n",
            "list",
            "exit",
        ])
        self.assertIn("Cancelled — nothing was added.", output)
        self.assertIn("No alarms set.", output)
        self.assertEqual(manager.list(), [])

    def test_bare_enter_on_confirmation_defaults_to_yes(self) -> None:
        output, manager = run_cli_with_inputs([
            "add 9:35 AM test",
            "",
            "exit",
        ])
        self.assertIn("Added alarm #1", output)
        self.assertEqual(len(manager.list()), 1)

    def test_confirmation_echoes_typed_text_and_countdown(self) -> None:
        output, _ = run_cli_with_inputs([
            "add 9:35 AM test",
            "n",
            "exit",
        ])
        self.assertIn("You typed '9:35 AM'", output)
        self.assertIn("Set this alarm? [Y/n]:", output)

    def test_add_duplicate_time_is_rejected_without_a_confirmation_prompt(self) -> None:
        # The second "add" must NOT consume an extra y/n input -- the
        # duplicate check happens before the confirmation prompt, so
        # "list" (not "y"/"n") is the very next scripted input consumed.
        output, manager = run_cli_with_inputs([
            "add 10:00 PM first",
            "y",
            "add 22:00 second",
            "list",
            "exit",
        ])
        self.assertIn("Added alarm #1", output)
        self.assertIn("alarm #1 is already set for", output)
        alarms = manager.list()
        self.assertEqual(len(alarms), 1)
        self.assertEqual(alarms[0].label, "first")

    def test_add_with_no_args_shows_usage_error(self) -> None:
        output, manager = run_cli_with_inputs([
            "add",
            "exit",
        ])
        self.assertIn("Error: usage: add <time> [label]", output)
        self.assertEqual(manager.list(), [])

    def test_invalid_time_shows_error_and_does_not_crash(self) -> None:
        output, manager = run_cli_with_inputs([
            "add not-a-time",
            "list",
            "exit",
        ])
        self.assertIn("Error: could not understand time", output)
        self.assertEqual(manager.list(), [])

    def test_cancel_unknown_id(self) -> None:
        output, _ = run_cli_with_inputs([
            "cancel 999",
            "exit",
        ])
        self.assertIn("Error: no alarm with id 999", output)

    def test_cancel_non_integer_id(self) -> None:
        output, _ = run_cli_with_inputs([
            "cancel abc",
            "exit",
        ])
        self.assertIn("is not a valid alarm id", output)

    def test_cancel_with_no_args_shows_usage_error(self) -> None:
        output, _ = run_cli_with_inputs([
            "cancel",
            "exit",
        ])
        self.assertIn("Error: usage: cancel <id>", output)

    def test_unknown_command_does_not_crash(self) -> None:
        output, _ = run_cli_with_inputs([
            "frobnicate",
            "list",
            "exit",
        ])
        self.assertIn("Unknown command", output)
        self.assertIn("No alarms set.", output)  # loop kept going after the bad command

    def test_blank_line_is_ignored(self) -> None:
        output, _ = run_cli_with_inputs([
            "",
            "list",
            "exit",
        ])
        self.assertIn("No alarms set.", output)

    def test_help_command(self) -> None:
        output, _ = run_cli_with_inputs([
            "help",
            "exit",
        ])
        self.assertIn("Commands:", output)
        self.assertIn("add <time>", output)

    def test_quit_alias_also_exits(self) -> None:
        output, _ = run_cli_with_inputs(["quit"])
        self.assertIn("Goodbye.", output)

    def test_keyboard_interrupt_exits_cleanly_no_traceback(self) -> None:
        manager = AlarmManager()
        cli = Cli(manager, poll_interval=0.05)
        output = io.StringIO()

        def fake_input(prompt: str = "") -> str:
            raise KeyboardInterrupt

        with patch("builtins.input", side_effect=fake_input), redirect_stdout(output):
            cli.run()  # must not raise

        self.assertIn("Goodbye.", output.getvalue())

    def test_eof_exits_cleanly(self) -> None:
        manager = AlarmManager()
        cli = Cli(manager, poll_interval=0.05)
        output = io.StringIO()

        def fake_input(prompt: str = "") -> str:
            raise EOFError

        with patch("builtins.input", side_effect=fake_input), redirect_stdout(output):
            cli.run()

        self.assertIn("Goodbye.", output.getvalue())


class RingingAlarmTests(unittest.TestCase):
    def test_rings_repeatedly_until_dismissed_with_c(self) -> None:
        manager = AlarmManager()
        _insert_overdue_alarm(manager, label="ring test")
        cli = Cli(manager, poll_interval=0.02, ring_interval=0.02)
        output = io.StringIO()
        inputs = iter(["c", "exit"])

        def fake_input(prompt: str = "") -> str:
            print(prompt, end="")
            # Give the scheduler + ring loop time to fire and beep a few
            # times before we "type" the dismiss command.
            time.sleep(0.15)
            try:
                return next(inputs)
            except StopIteration:
                raise EOFError

        with patch("builtins.input", side_effect=fake_input), redirect_stdout(output):
            cli.run()

        text = output.getvalue()
        self.assertIn("ALARM: ring test", text)
        self.assertGreaterEqual(text.count("\a"), 2, "expected multiple bell characters from the ring loop")
        self.assertIn("Dismissed 1 ringing alarm(s).", text)

    def test_close_and_dismiss_are_aliases_for_c(self) -> None:
        for alias in ("close", "dismiss"):
            with self.subTest(alias=alias):
                manager = AlarmManager()
                _insert_overdue_alarm(manager, label="ring test")
                cli = Cli(manager, poll_interval=0.02, ring_interval=0.02)
                output = io.StringIO()
                inputs = iter([alias, "exit"])

                def fake_input(prompt: str = "") -> str:
                    time.sleep(0.1)
                    try:
                        return next(inputs)
                    except StopIteration:
                        raise EOFError

                with patch("builtins.input", side_effect=fake_input), redirect_stdout(output):
                    cli.run()

                self.assertIn("Dismissed 1 ringing alarm(s).", output.getvalue())

    def test_dismiss_with_nothing_ringing(self) -> None:
        output, _ = run_cli_with_inputs(["c", "exit"])
        self.assertIn("No alarm is currently ringing.", output)

    def test_ringing_thread_stops_after_dismiss(self) -> None:
        # After 'c', no further bell characters should show up even if we
        # wait past another ring_interval -- proves the loop actually
        # stopped rather than just being outrun by the test.
        manager = AlarmManager()
        _insert_overdue_alarm(manager, label="ring test")
        cli = Cli(manager, poll_interval=0.02, ring_interval=0.02)
        output = io.StringIO()
        inputs = iter(["c", "exit"])

        def fake_input(prompt: str = "") -> str:
            time.sleep(0.1)
            try:
                return next(inputs)
            except StopIteration:
                raise EOFError

        with patch("builtins.input", side_effect=fake_input), redirect_stdout(output):
            cli.run()

        count_at_exit = output.getvalue().count("\a")
        time.sleep(0.1)  # would pick up more bells here if the loop hadn't stopped
        self.assertEqual(output.getvalue().count("\a"), count_at_exit)

    def test_shutdown_stops_ringing_without_needing_dismiss(self) -> None:
        # Ctrl+C / exit while an alarm is still ringing must not hang or
        # leave the bell thread doing anything visible after Goodbye.
        manager = AlarmManager()
        _insert_overdue_alarm(manager, label="ring test")
        cli = Cli(manager, poll_interval=0.02, ring_interval=0.02)
        output = io.StringIO()
        inputs = iter(["exit"])

        def fake_input(prompt: str = "") -> str:
            time.sleep(0.1)
            try:
                return next(inputs)
            except StopIteration:
                raise EOFError

        with patch("builtins.input", side_effect=fake_input), redirect_stdout(output):
            cli.run()

        self.assertIn("Goodbye.", output.getvalue())


if __name__ == "__main__":
    unittest.main()
