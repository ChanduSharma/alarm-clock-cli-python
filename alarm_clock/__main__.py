"""Entry point: `python -m alarm_clock`."""
from .cli import Cli
from .manager import AlarmManager


def main() -> None:
    manager = AlarmManager()
    Cli(manager).run()


if __name__ == "__main__":
    main()
