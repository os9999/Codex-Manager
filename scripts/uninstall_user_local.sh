#!/usr/bin/env bash
# Uninstall the user-local Codex Manager installation.
#
#   scripts/uninstall_user_local.sh [--purge-data] [--no-stop]
#
# Only this application's own launchers, user units, desktop entry, icons and
# code directory are removed. ~/.codex, the Codex executable, credentials and
# unrelated projects are never touched. Application data (settings, history
# and verified backups under ~/.local/share/codex-manager) is preserved unless
# --purge-data is passed.
set -euo pipefail

PURGE_DATA=0
DO_STOP=1
while [ $# -gt 0 ]; do
  case "$1" in
    --purge-data) PURGE_DATA=1; shift ;;
    --no-stop) DO_STOP=0; shift ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

APP_PREFIX="${CODEX_MANAGER_PREFIX:-$HOME/.local/share/codex-manager-app}"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/codex-manager"
BIN_DIR="$HOME/.local/bin"
UNIT_DIR="$HOME/.config/systemd/user"
DESKTOP_DIR="$HOME/.local/share/applications"
ICON_SCALABLE_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
ICON_PNG_DIR="$HOME/.local/share/icons/hicolor/256x256/apps"

if [ "$DO_STOP" -eq 1 ] && command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1; then
  echo "==> Disabling Codex Manager user service and timer"
  systemctl --user disable --now codex-manager.timer codex-manager.service codex-manager-trigger.service >/dev/null 2>&1 || true
fi

for name in codex-manager codex-manager-gui codex-manager-service codex-manager-trigger; do
  target="$BIN_DIR/$name"
  if [ -f "$target" ] && grep -q "Codex Manager user-local launcher" "$target" 2>/dev/null; then
    rm -f "$target"
    echo "Removed launcher $target"
  fi
done

for unit in codex-manager.service codex-manager-trigger.service codex-manager.timer; do
  target="$UNIT_DIR/$unit"
  if [ -f "$target" ] && grep -q "Codex Manager" "$target" 2>/dev/null; then
    rm -f "$target"
    echo "Removed unit $target"
  fi
  for backup in "$UNIT_DIR/$unit".bak-*; do
    [ -e "$backup" ] || continue
    if grep -q "Codex Manager" "$backup" 2>/dev/null; then
      rm -f "$backup"
    fi
  done
done

if [ -f "$DESKTOP_DIR/codex-manager.desktop" ] && grep -q "Codex Manager" "$DESKTOP_DIR/codex-manager.desktop" 2>/dev/null; then
  rm -f "$DESKTOP_DIR/codex-manager.desktop"
  echo "Removed desktop entry"
fi
for backup in "$DESKTOP_DIR/codex-manager.desktop".bak-*; do
  [ -e "$backup" ] || continue
  if grep -q "Codex Manager" "$backup" 2>/dev/null; then
    rm -f "$backup"
  fi
done
rm -f "$ICON_SCALABLE_DIR/codex-manager.svg" "$ICON_PNG_DIR/codex-manager.png"

if [ "$DO_STOP" -eq 1 ] && command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1; then
  systemctl --user daemon-reload || true
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$DESKTOP_DIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -t -f "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi

if [ -d "$APP_PREFIX" ]; then
  rm -rf "$APP_PREFIX"
  echo "Removed application code directory $APP_PREFIX"
fi

if [ "$PURGE_DATA" -eq 1 ]; then
  if [ -d "$DATA_DIR" ]; then
    rm -rf "$DATA_DIR"
    echo "Purged application data directory $DATA_DIR"
  fi
else
  echo "Preserved application data and verified backups in $DATA_DIR (pass --purge-data to remove)."
fi
echo "Codex itself (~/.codex and the codex executable) was not modified."
