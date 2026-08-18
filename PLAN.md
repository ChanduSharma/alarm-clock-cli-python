# CLI Alarm Clock — Implementation Plan

## Constraints
- 30-minute coding challenge — scope is intentionally minimal but clean.
- Standard library only (no third-party deps).
- No web UI, no persistence (in-memory for the life of the process).
- Multi-file, separated by concern (not a single script).
- Ctrl+C exits cleanly — no stack trace.
- Main thread (user input/commands) is never blocked while alarms wait to fire.

## Architecture

```
alarm_clock/
├── __init__.py
├── __main__.py      # entry point: `python -m alarm_clock`
├── models.py         # Alarm dataclass + AlarmStatus enum
├── time_parser.py    # parses human time strings -> next datetime
├── scheduler.py       # background thread: watches alarms, fires due ones
├── manager.py         # AlarmManager: add/list/cancel, owns the alarm store + lock
└── cli.py             # REPL: reads commands, calls manager, prints output

tests/
├── test_time_parser.py
├── test_manager.py
├── test_scheduler.py
└── test_cli.py
```

### `models.py`
- `AlarmStatus` enum: `PENDING`, `FIRED`, `CANCELLED`.
- `Alarm` dataclass: `id: int`, `label: str`, `trigger_at: datetime`, `status: AlarmStatus`.

### `time_parser.py`
- `parse_time(text: str, now: datetime | None = None) -> datetime`
- Accepts 24h (`"14:30"`, `"7:05"`) and 12h (`"2:30 PM"`, `"7am"`, `"7:05 AM"`) forms, case-insensitive, optional space before AM/PM.
- Tries a fixed list of `strptime` formats; raises `ValueError` with a clear message on no match or out-of-range values (e.g. `"25:00"`, `"7:61"`).
- Always resolves to the *next* occurrence: if the parsed time-of-day is already past for `now` (default `datetime.now()`), roll forward to tomorrow.
- Pure function, no I/O → easiest unit to test exhaustively.

### `manager.py`
- `AlarmManager` — in-memory store (`dict[int, Alarm]`), a `threading.Lock` for safe concurrent access, and an auto-incrementing id.
- `add(text: str, label: str = "") -> Alarm` — parses time via `time_parser`, stores alarm.
- `list() -> list[Alarm]` — sorted by `trigger_at`.
- `cancel(alarm_id: int) -> bool` — marks cancelled / removes; returns False if not found.
- `due_alarms(now: datetime) -> list[Alarm]` — used by the scheduler; marks them `FIRED` atomically so each fires once.
- No printing/threading concerns here — pure state + business logic, easy to unit test.

### `scheduler.py`
- `AlarmScheduler(manager, on_fire: Callable[[Alarm], None], poll_interval=1.0)`
- Runs as a `daemon=True` background `threading.Thread`.
- Loop: every `poll_interval` seconds, ask manager for due alarms, invoke `on_fire` for each, until a `threading.Event` (`stop_event`) is set.
- `.start()` / `.stop()` (sets the event, joins thread with timeout).
- Decoupled from CLI: `on_fire` callback lets `cli.py` decide how to display/ring (e.g. print + `\a` bell), scheduler doesn't know about stdout.

### `cli.py`
- Simple REPL using `input()` in the main thread — this is fine because the scheduler runs on its own thread, so pending alarms still fire while the user is at the prompt or typing.
- Command pattern: `<command> [args...]`, whitespace-split for the command word, rest of line passed through as-is (so labels can contain spaces). Command word is case-insensitive.
- Catches `KeyboardInterrupt` (Ctrl+C) and `EOFError` (Ctrl+D) around the input loop, stops the scheduler thread, prints a short goodbye, exits 0 — no traceback ever reaches the user.
- Also installs a `signal.SIGINT` handler as a belt-and-suspenders guard in case Ctrl+C lands during a non-`input()` moment (e.g. while an alarm is printing).

#### Command patterns (exact)

**`add <time> [label...]`**
```
> add 7:30 AM
You typed '7:30 AM' → 07:30 AM tomorrow, in 9h 12m. Set this alarm? [Y/n]: y
Added alarm #1 for 07:30 AM tomorrow (in 9h 12m).

> add 19:45 Team standup
You typed '19:45' → 07:45 PM today, in 3h 4m. Set this alarm? [Y/n]: y
Added alarm #2 for 07:45 PM today (in 3h 4m).

> add 9:35am
You typed '9:35am' → 09:35 AM today, in 11m. Set this alarm? [Y/n]: n
Cancelled — nothing was added.
```
- `<time>` is always the first whitespace-delimited token(s) matched greedily against known time patterns (`H:MM`, `H:MM AM/PM`, `HAM/PM` etc. — see `time_parser.py`). Simplest robust rule for the 30-min budget: **time is everything up to and including an optional `AM`/`PM` token**; whatever remains on the line is the label.
  - `"7:30 AM Wake up"` → time=`"7:30 AM"`, label=`"Wake up"`
  - `"19:45 Team standup"` → time=`"19:45"`, label=`"Team standup"`
- Label is optional; if omitted, defaults to `""` and displays as `(no label)` in `list`.
- On parse failure: prints `Error: could not understand time '<input>'. Try formats like '7:30 AM' or '19:45'.` — no traceback, loop continues. No confirmation prompt is shown in this case (nothing valid was parsed yet).
- **Confirmation step (always shown on successful parse):** echoes the literal text typed next to the resolved interpretation — explicit `today`/`tomorrow` and a human countdown (`in 11m`, `in 9h 12m`) — specifically so an AM/PM slip or an unintended day-rollover is visible *before* the alarm is committed. Default answer is `Y` (bare Enter confirms); anything else (`n`, `no`, ...) aborts with no alarm added and no error. This is a same-day case, not an error: a time later than "now" today (e.g. `9:35 AM` typed at `9:24 AM`) resolves to *today*; only a time already passed today rolls to tomorrow.
- `time_parser.py` exposes both the parse function and a shared `format_delta(now, trigger_at) -> str` helper (`"in 11m"`, `"in 9h 12m"`) reused by this confirmation prompt and by `list`, so the countdown formatting logic lives in exactly one place.
- **Duplicate rejection:** `AlarmManager.add()` checks the *resolved* `trigger_at`, not the raw text, against every pending alarm before inserting — so `10:00 PM` and `22:00` are recognized as the same duplicate even though the typed text differs. The check runs inside the same lock as the insert (atomic — no race between two concurrent adds for the same time). `cli.py` also pre-checks via `AlarmManager.find_conflict()` *before* showing the confirm prompt, so the user isn't asked to confirm something that's about to be rejected:
```
> add 10:00pm dinner alarm
You typed '10:00 pm' → 10:00 PM today, in 11h 55m. Set this alarm? [Y/n]: y
Added alarm #1 for 10:00 PM today (in 11h 55m).

> add 22:00 another one
Error: alarm #1 is already set for 10:00 PM today (dinner alarm).
```
- Cancelling the conflicting alarm frees up that time slot again — duplicate detection only looks at currently-pending alarms, not history.

**`list`**
```
> list
ID  TIME       DATE      LABEL           STATUS
1   07:30 AM   tomorrow  (no label)      pending
2   07:45 PM   today     Team standup    pending
3   07:30 AM   tomorrow  wake up         pending
```
- Empty state: `No alarms set.`
- Sorted by `trigger_at` ascending. Shows only `PENDING` alarms by default (fired/cancelled ones are pruned — see manager notes below).

**`cancel <id>`**
```
> cancel 2
Cancelled alarm #2 (Team standup).

> cancel 99
Error: no alarm with id 99.
```
- `<id>` must be an integer; non-integer input → `Error: '<id>' is not a valid alarm id.`
- Cancelling removes the alarm from the active store entirely (not just a status flag the user has to filter around) — simplifies `list` and `due_alarms`.

**Other commands**: `help` (prints the command list above), `exit`/`quit` (graceful shutdown, same path as Ctrl+C).

### `__main__.py`
- Wires `AlarmManager` → `AlarmScheduler` → `cli.run()`. Single composition point.

## Alarm firing behavior
- On fire: print a visible banner (e.g. `\n🔔 ALARM: <label> (<time>) — type 'c' to silence it\n> `) including one terminal bell char `\a`, then reprint the `> ` prompt so the REPL looks clean. No blocking/modal popup — just async output interleaved with input.
- If the alarm fired more than ~2× `poll_interval` late (e.g. `2h 12m` late instead of the usual sub-second lateness), append a note: `(was due 07:30 AM, 2h 12m ago — system may have been asleep)`. On-time fires show no such note.
- **Keeps ringing until dismissed**, not a one-shot beep: firing spawns a dedicated daemon thread per alarm that loops `sys.stdout.write("\a")` + `stop_event.wait(ring_interval)` (default 1s) until its `stop_event` is set. Runs independently of the REPL's `input()`, so the ring never blocks command entry.
- `c` (aliases `close`, `dismiss`) stops **all** currently-ringing alarms and reports how many were silenced; with nothing ringing it prints `No alarm is currently ringing.` On shutdown (`exit`/`quit`/Ctrl+C), all ringing threads are stopped before the process exits — nothing lingers past `Goodbye.`.

## Behavior under system sleep / suspend
- The scheduler never measures *elapsed* time (no countdown, no `time.monotonic()`); every poll does one absolute comparison: `alarm.trigger_at <= datetime.now()`.
- When the OS suspends the machine, the scheduler's background thread is suspended too — nothing runs, nothing is "missed" in code, it simply doesn't get CPU time.
- On wake, the first poll after resume sees `datetime.now()` has jumped forward. If `trigger_at` falls anywhere before that (including *during* the sleep window), the comparison is true and the alarm fires immediately on that first post-wake poll — late by roughly the sleep duration, not silently dropped.
- This means `datetime.now()` (wall-clock) is the deliberate choice over a monotonic clock: an alarm is inherently about wall-clock time ("ring at 7:30 AM"), and wall-clock is exactly what keeps advancing correctly across a suspend with zero special-case code.

## Testing plan (`unittest`, stdlib only)

**`test_time_parser.py`**
- 24h valid: `"09:00"`, `"23:59"`, `"0:00"`.
- 12h valid: `"7:30 AM"`, `"7:30am"`, `"12:00 PM"` (noon), `"12:00 AM"` (midnight), `"7am"`.
- Rolls to tomorrow when time-of-day already passed today (inject fixed `now`).
- Schedules today when time-of-day is still ahead today (inject fixed `now`).
- Invalid: empty string, garbage text, `"25:00"`, `"7:61"`, `"13:00 PM"`, missing AM/PM ambiguity handled per format list.
- Whitespace tolerance (`"  7:30 am  "`).

**`test_manager.py`**
- Add returns an Alarm with incrementing ids.
- List returns alarms sorted by trigger time.
- Cancel existing id → True, alarm no longer in active list.
- Cancel unknown id → False, no exception.
- `due_alarms(now)` only returns alarms whose `trigger_at <= now` and only once (idempotent — second call returns nothing for the same alarm).
- Adding with invalid time string propagates a `ValueError` (manager doesn't swallow it).

**`test_scheduler.py`**
- Use a fake/injectable clock or a manager with a manually-inserted past-due alarm + short `poll_interval` to keep tests fast (e.g. `0.05s`).
- `on_fire` callback is invoked exactly once per due alarm.
- Stopping the scheduler joins the thread within a bounded timeout (test doesn't hang).
- Alarm firing doesn't block: scheduler thread is verified `daemon=True`.
- **Sleep/suspend simulation:** insert an alarm whose `trigger_at` is hours in the past relative to real `datetime.now()` (simulating "we just woke up and slept through it") and assert `on_fire` still fires it exactly once on the very next poll — proves the `<=` absolute-time comparison catches a large forward jump instead of requiring an exact-match tick.

**`test_cli.py`**
- Feed a scripted sequence of commands via monkeypatched `input()` (e.g. `["add 7:30 AM test", "list", "cancel 1", "list", "exit"]`) and assert printed output / manager state transitions.
- `KeyboardInterrupt` during `input()` results in clean exit (no exception propagates out of `run()`).
- Unknown command prints a helpful error, doesn't crash the loop.

## Out of scope (explicitly, given the 30-min budget)
- Persistence across restarts.
- Recurring/repeating alarms, snooze.
- Timezones (uses local system time only).
- Config files / argparse flags beyond the REPL.

---
**Open questions for you before I start implementing** — see below.
