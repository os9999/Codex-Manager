"""Codex Manager: adaptive management and maintenance for the Codex desktop CLI.

The public package keeps engine imports lightweight: the PySide6 GUI lives in
``codex_manager.gui`` and is only imported when the desktop client starts.
"""

__all__ = ["__version__", "APP_ID", "APP_NAME"]

__version__ = "1.0.0"
APP_ID = "codex-manager"
APP_NAME = "Codex Manager"
