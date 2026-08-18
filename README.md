# alarm-clock-cli-python

A CLI alarm clock. Standard library only — no web UI, no persistence
(alarms live for the process's lifetime). See [PLAN.md](PLAN.md) for the
full design.

## Run

```
python3 -m alarm_clock
```

## Commands

```
add <time> [label]   Add an alarm, e.g. 'add 7:30 AM Wake up' or 'add 19:45'
list                 List pending alarms
cancel <id>          Cancel a pending alarm by id
c | close | dismiss  Silence a ringing alarm
help                 Show the command list
exit | quit          Exit (Ctrl+C also works)
```

`add` always shows a confirmation ("You typed '9:35am' → 09:35 AM today,
in 11m. Set this alarm? [Y/n]") before committing, to catch AM/PM typos —
press Enter to accept. Adding a time that's already set — even in a
different format, e.g. `10:00 PM` vs `22:00` — is rejected as a
duplicate before that prompt even shows up.

Alarms are checked by a background thread, so they still fire while
you're at the prompt; the CLI is never blocked waiting on one. When one
fires it keeps ringing (looping the terminal bell) until you dismiss it
with `c`.

## Tests

```
python3 -m unittest discover -s tests -v
```
