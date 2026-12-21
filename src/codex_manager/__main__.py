"""Allow ``python -m codex_manager`` to launch the CLI."""

from .cli import main

if __name__ == "__main__":
    raise SystemExit(main())
