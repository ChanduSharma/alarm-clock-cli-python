"""A standard-library-only CLI alarm clock.

Package layout (one concern per module):
    models.py       Alarm data model
    time_parser.py  human time string -> absolute datetime, + duration formatting
    manager.py      in-memory, thread-safe alarm store (add/list/cancel)
    scheduler.py    background thread that fires due alarms
    cli.py          interactive REPL wiring it all together
"""

__all__ = ["__version__"]
__version__ = "0.1.0"
