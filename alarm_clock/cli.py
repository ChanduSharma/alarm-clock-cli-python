"""Interactive REPL: add / list / cancel / help / exit.

Runs on the main thread via input(); the AlarmScheduler runs on its own
daemon thread, so pending alarms still fire while the user is at the
prompt or mid-command -- the main thread is never what alarms wait on.
"""
from __future__ import annotations

import re
import sys
import threading
from datetime import datetime, timedelta

from .manager import AlarmManager, DuplicateAlarmError
from .models import Alarm
from .scheduler import AlarmScheduler
from .time_parser import format_delta, format_duration, parse_time

HELP_TEXT = """\
Commands:
  add <time> [label]   Add an alarm, e.g. 'add 7:30 AM Wake up' or 'add 19:45'
  list                 List pending alarms
  cancel <id>          Cancel a pending alarm by id
  c | close | dismiss  Silence a ringing alarm
  help                 Show this message
  exit | quit          Exit (Ctrl+C also works)"""

# Splits "7:30 AM Wake up" -> time="7:30 AM", label="Wake up".
# Time is the leading H or H:MM (minutes may be 1 or 2 digits, e.g. "7:5"
# for 7:05 -- strptime's %M accepts single-digit minutes, so the split
# regex has to as well or it'd wrongly shove ":5am" into the label),
# optionally followed by an AM/PM token; everything after that is the
# label.
_TIME_LABEL_RE = re.compile(r"^(\d{1,2}(?::\d{1,2})?)\s*([APap][Mm])?\s*(.*)$")


def _split_time_and_label(arg_text: str) -> tuple[str, str]:
    match = _TIME_LABEL_RE.match(arg_text.strip())
    if not match:
        return "", ""
    time_part, meridiem, label = match.groups()
    if meridiem:
        time_part = f"{time_part} {meridiem}"
    return time_part, label.strip()


def _format_alarm_row(alarm: Alarm) -> str:
    time_str = alarm.trigger_at.strftime("%I:%M %p")
    day = "today" if alarm.trigger_at.date() == datetime.now().date() else "tomorrow"
    label = alarm.label or "(no label)"
    return f"{alarm.id:<4}{time_str:<11}{day:<10}{label}"


class Cli:
    def __init__(
        self,
        manager: AlarmManager,
        poll_interval: float = 1.0,
        ring_interval: float = 1.0,
    ) -> None:
        self._manager = manager
        self._running = True
        self._ring_interval = ring_interval
        # alarm id -> Event; set means "stop ringing this one". Written
        # from both the scheduler thread (on fire) and the main thread
        # (on dismiss), so it's guarded by its own lock.
        self._ringing: dict[int, threading.Event] = {}
        self._ringing_lock = threading.Lock()
        self._scheduler = AlarmScheduler(manager, on_fire=self._on_alarm_fired, poll_interval=poll_interval)

    # -- alarm firing / ringing ------------------------------------------

    def _on_alarm_fired(self, alarm: Alarm) -> None:
        now = datetime.now()
        lateness = now - alarm.trigger_at
        time_str = alarm.trigger_at.strftime("%I:%M %p")
        note = ""
        if lateness > timedelta(seconds=2 * self._scheduler.poll_interval):
            note = f" (was due {time_str}, {format_duration(lateness)} ago — system may have been asleep)"
        label = alarm.label or "(no label)"
        sys.stdout.write(f"\n\a\U0001f514 ALARM: {label} ({time_str}){note} — type 'c' to silence it\n> ")
        sys.stdout.flush()

        stop_event = threading.Event()
        with self._ringing_lock:
            self._ringing[alarm.id] = stop_event
        threading.Thread(target=self._ring_loop, args=(alarm.id, stop_event), daemon=True).start()

    def _ring_loop(self, alarm_id: int, stop_event: threading.Event) -> None:
        """Keeps emitting the terminal bell until `stop_event` is set (by
        the 'c'/'close'/'dismiss' command, or on shutdown) -- runs on its
        own thread so it never blocks the REPL's input() loop.
        """
        while not stop_event.is_set():
            sys.stdout.write("\a")
            sys.stdout.flush()
            stop_event.wait(self._ring_interval)
        with self._ringing_lock:
            self._ringing.pop(alarm_id, None)

    def _stop_all_ringing(self) -> list[int]:
        with self._ringing_lock:
            ids = list(self._ringing.keys())
            for stop_event in self._ringing.values():
                stop_event.set()
            self._ringing.clear()
        return ids

    def _handle_dismiss(self) -> None:
        ids = self._stop_all_ringing()
        if ids:
            print(f"Dismissed {len(ids)} ringing alarm(s).")
        else:
            print("No alarm is currently ringing.")

    # -- commands ------------------------------------------------------

    def _handle_add(self, arg_text: str) -> None:
        arg_text = arg_text.strip()
        if not arg_text:
            print("Error: usage: add <time> [label]")
            return
        time_text, label = _split_time_and_label(arg_text)
        if not time_text:
            # Doesn't even look like it starts with a time (e.g. pure
            # garbage text) -- fall through to parse_time on the raw text
            # so the user gets a specific "could not understand" message
            # instead of a generic usage error.
            time_text, label = arg_text, ""
        try:
            trigger_at = parse_time(time_text)
        except ValueError as exc:
            print(f"Error: {exc}")
            return

        now = datetime.now()
        day = "today" if trigger_at.date() == now.date() else "tomorrow"
        delta_str = format_delta(now, trigger_at)
        time_str = trigger_at.strftime("%I:%M %p")

        # Check for a duplicate before asking the user to confirm -- no
        # point prompting for something we're about to reject anyway.
        # 10:00 PM and 22:00 both resolve to the same trigger_at, so this
        # catches duplicates across 12h/24h input styles too.
        conflict = self._manager.find_conflict(trigger_at)
        if conflict is not None:
            conflict_label = f" ({conflict.label})" if conflict.label else ""
            print(f"Error: alarm #{conflict.id} is already set for {time_str} {day}{conflict_label}.")
            return

        answer = input(
            f"You typed {time_text!r} → {time_str} {day}, {delta_str}. Set this alarm? [Y/n]: "
        ).strip().lower()
        if answer not in ("", "y", "yes"):
            print("Cancelled — nothing was added.")
            return

        try:
            alarm = self._manager.add(time_text, label=label, now=now)
        except DuplicateAlarmError as exc:
            # Rare race: something else added the same time between our
            # check above and now. Still no crash, still no duplicate.
            print(f"Error: {exc}")
            return
        print(f"Added alarm #{alarm.id} for {time_str} {day} ({delta_str}).")

    def _handle_list(self) -> None:
        alarms = self._manager.list()
        if not alarms:
            print("No alarms set.")
            return
        print(f"{'ID':<4}{'TIME':<11}{'DATE':<10}LABEL")
        for alarm in alarms:
            print(_format_alarm_row(alarm))

    def _handle_cancel(self, arg_text: str) -> None:
        arg_text = arg_text.strip()
        if not arg_text:
            print("Error: usage: cancel <id>")
            return
        try:
            alarm_id = int(arg_text)
        except ValueError:
            print(f"Error: {arg_text!r} is not a valid alarm id.")
            return

        alarm = next((a for a in self._manager.list() if a.id == alarm_id), None)
        if self._manager.cancel(alarm_id):
            label = alarm.label if alarm and alarm.label else "no label"
            print(f"Cancelled alarm #{alarm_id} ({label}).")
        else:
            print(f"Error: no alarm with id {alarm_id}.")

    def _dispatch(self, line: str) -> None:
        line = line.strip()
        if not line:
            return
        command, _, rest = line.partition(" ")
        command = command.lower()
        if command == "add":
            self._handle_add(rest)
        elif command == "list":
            self._handle_list()
        elif command == "cancel":
            self._handle_cancel(rest)
        elif command in ("c", "close", "dismiss"):
            self._handle_dismiss()
        elif command == "help":
            print(HELP_TEXT)
        elif command in ("exit", "quit"):
            self._running = False
        else:
            print(f"Unknown command: {command!r}. Type 'help' for a list of commands.")

    # -- main loop -------------------------------------------------------

    def run(self) -> None:
        print("Alarm Clock CLI. Type 'help' for commands, Ctrl+C to exit.")
        self._scheduler.start()
        try:
            while self._running:
                try:
                    line = input("> ")
                except EOFError:
                    break
                self._dispatch(line)
        except KeyboardInterrupt:
            pass
        finally:
            self._stop_all_ringing()
            self._scheduler.stop()
            print("\nGoodbye.")
