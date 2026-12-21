"""Entry point used by the user timer: wake a running daemon or fall back once."""

from __future__ import annotations

from .cli import trigger_main


def main() -> int:
    return trigger_main()


if __name__ == "__main__":
    raise SystemExit(main())
