#!/usr/bin/env bash
# Install Codex Manager for the current user without sudo.
#
#   scripts/install_user_local.sh [--deb PATH] [--python PATH] [--no-start]
#
# The standard Debian package payload is extracted under
# ~/.local/share/codex-manager-app (application code only); application data,
# settings and backups live under ~/.local/share/codex-manager. Nothing under
# ~/.codex is modified by this installer.
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_DIR="$(cd "$SCRIPT_DIR/.." && pwd)"

APP_PREFIX="${CODEX_MANAGER_PREFIX:-$HOME/.local/share/codex-manager-app}"
DATA_DIR="${XDG_DATA_HOME:-$HOME/.local/share}/codex-manager"
BIN_DIR="$HOME/.local/bin"
UNIT_DIR="$HOME/.config/systemd/user"
DESKTOP_DIR="$HOME/.local/share/applications"
ICON_SCALABLE_DIR="$HOME/.local/share/icons/hicolor/scalable/apps"
ICON_PNG_DIR="$HOME/.local/share/icons/hicolor/256x256/apps"

DEB=""
PYTHON_BIN=""
START=1
while [ $# -gt 0 ]; do
  case "$1" in
    --deb) DEB="${2:?--deb requires a path}"; shift 2 ;;
    --python) PYTHON_BIN="${2:?--python requires a path}"; shift 2 ;;
    --no-start) START=0; shift ;;
    -h|--help) sed -n '2,10p' "$0"; exit 0 ;;
    *) echo "Unknown argument: $1" >&2; exit 2 ;;
  esac
done

case "$BIN_DIR$APP_PREFIX$UNIT_DIR" in
  *[[:space:]]*) echo "Home path contains whitespace; user-local systemd unit paths require manual adjustment." >&2; exit 2 ;;
esac

TMP="$(mktemp -d "${TMPDIR:-/tmp}/codex-manager-install.XXXXXX")"
NEW_PREFIX="${APP_PREFIX}.new.$$"
OLD_PREFIX="${APP_PREFIX}.old.$$"
cleanup() {
  rm -rf "$TMP" "$NEW_PREFIX"
  if [ -d "$OLD_PREFIX" ] && [ ! -d "$APP_PREFIX" ]; then
    mv "$OLD_PREFIX" "$APP_PREFIX" 2>/dev/null || true
  else
    rm -rf "$OLD_PREFIX" 2>/dev/null || true
  fi
}
trap cleanup EXIT

# 1. Build or locate the .deb package.
if [ -z "$DEB" ]; then
  DEB="$(ls -1t "$REPO_DIR"/dist/codex-manager_*_all.deb 2>/dev/null | head -n 1 || true)"
fi
if [ -z "$DEB" ] || [ ! -f "$DEB" ]; then
  echo "==> Building Debian package"
  "$REPO_DIR/scripts/build_deb.sh"
  DEB="$(ls -1t "$REPO_DIR"/dist/codex-manager_*_all.deb | head -n 1)"
fi
if [ ! -f "$DEB" ]; then
  echo "Debian package not found: $DEB" >&2
  exit 1
fi
DEB="$(cd "$(dirname "$DEB")" && pwd)/$(basename "$DEB")"
echo "==> Using package: $DEB"
echo "    SHA-256: $(sha256sum "$DEB" | cut -d' ' -f1)"

# 2. Choose a Python interpreter that actually has PySide6 (widgets + SVG).
check_python() {
  local candidate="$1"
  [ -n "$candidate" ] || return 1
  if [ -x "$candidate" ]; then
    "$candidate" -c 'import PySide6, PySide6.QtWidgets, PySide6.QtSvg' >/dev/null 2>&1
    return $?
  fi
  if command -v "$candidate" >/dev/null 2>&1; then
    "$candidate" -c 'import PySide6, PySide6.QtWidgets, PySide6.QtSvg' >/dev/null 2>&1
    return $?
  fi
  return 1
}
CHOSEN=""
for candidate in "$PYTHON_BIN" "${CODEX_MANAGER_PYTHON:-}" "$REPO_DIR/.venv/bin/python" "python3"; do
  if [ -n "$candidate" ] && check_python "$candidate"; then
    CHOSEN="$("$candidate" -c 'import sys; print(sys.executable)')"
    break
  fi
done
if [ -z "$CHOSEN" ]; then
  echo "No Python interpreter with PySide6 (QtWidgets + QtSvg) was found." >&2
  echo "Install python3-pyside6.qtwidgets / python3-pyside6.qtsvg, or pass --python /path/to/python." >&2
  exit 1
fi
echo "==> Python runtime with PySide6: $CHOSEN"

# 3. Extract the Debian payload and stage the application code.
echo "==> Extracting package payload"
dpkg-deb -x "$DEB" "$TMP/extract"
SRC_TREE="$TMP/extract/usr/lib/codex-manager/src"
if [ ! -f "$SRC_TREE/codex_manager/__init__.py" ]; then
  echo "Package payload is missing codex_manager source" >&2
  exit 1
fi
mkdir -p "$NEW_PREFIX/lib"
cp -a "$SRC_TREE" "$NEW_PREFIX/lib/src"
if [ -f "$TMP/extract/usr/lib/codex-manager/README.md" ]; then
  cp -a "$TMP/extract/usr/lib/codex-manager/README.md" "$NEW_PREFIX/lib/README.md"
fi
mkdir -p "$NEW_PREFIX/lib"
cp -a "$SRC_TREE" "$NEW_PREFIX/lib/src"
if [ -f "$TMP/extract/usr/lib/codex-manager/README.md" ]; then
  cp -a "$TMP/extract/usr/lib/codex-manager/README.md" "$NEW_PREFIX/lib/README.md"
fi

# 3b. Create a dedicated, user-local managed Python runtime under the app
# prefix so the installed application never depends on the development
# repository's .venv and survives moving or deleting that repository.
RUNTIME="$NEW_PREFIX/runtime"
echo "==> Creating dedicated user-local runtime at $RUNTIME"
python3 -m venv "$RUNTIME"
CHOSEN_SITE="$( "$CHOSEN" -c "import site; print(site.getsitepackages()[0])" )"
RUNTIME_SITE="$( "$RUNTIME/bin/python" -c "import site; print(site.getsitepackages()[0])" )"
cp -a "$CHOSEN_SITE/PySide6" "$RUNTIME_SITE/"
cp -a "$CHOSEN_SITE/shiboken6" "$RUNTIME_SITE/"
"$RUNTIME/bin/python" -c "import PySide6, PySide6.QtWidgets, PySide6.QtSvg; print('runtime PySide6', PySide6.__version__, 'OK')"

cat > "$NEW_PREFIX/runtime-python" <<EOF
#!/bin/sh
# Codex Manager dedicated runtime Python wrapper.
# Executes the managed runtime interpreter directly so CPython's sys.argv[0]
# resolves inside this runtime and its pyvenv.cfg is honored.  This runtime
# is self-contained (PySide6 + shiboken6 are copied into it) and does not
# depend on the development repository or any other .venv.
exec "$APP_PREFIX/runtime/bin/python" "\$@"
EOF
chmod 0755 "$NEW_PREFIX/runtime-python"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' "$NEW_PREFIX/lib/src/codex_manager/__init__.py")"
DEB_SHA="$(sha256sum "$DEB" | cut -d' ' -f1)"
cat > "$NEW_PREFIX/install.json" <<EOF
{
  "version": "$VERSION",
  "package": "$(basename "$DEB")",
  "package_sha256": "$DEB_SHA",
  "python": "$APP_PREFIX/runtime/bin/python",
  "runtime": "$RUNTIME",
  "installed_at": "$(date -u +%Y-%m-%dT%H:%M:%SZ)",
  "prefix": "$APP_PREFIX",
  "data_dir": "$DATA_DIR"
}
EOF

# 4. Swap the application code directory into place.
mkdir -p "$(dirname "$APP_PREFIX")"
if [ -d "$APP_PREFIX" ]; then
  mv "$APP_PREFIX" "$OLD_PREFIX"
fi
mv "$NEW_PREFIX" "$APP_PREFIX"

# 5. Launchers.
mkdir -p "$BIN_DIR"
write_launcher() {
  local name="$1" module="$2"
  local target="$BIN_DIR/$name"
  cat > "$target" <<EOF
#!/bin/sh
# Codex Manager user-local launcher (installed by scripts/install_user_local.sh)
PREFIX="\${CODEX_MANAGER_PREFIX:-$APP_PREFIX}"
if [ -x "\$PREFIX/runtime-python" ]; then
  PY="\$PREFIX/runtime-python"
else
  PY="\${CODEX_MANAGER_PYTHON:-python3}"
fi
export PYTHONPATH="\$PREFIX/lib/src\${PYTHONPATH:+:\$PYTHONPATH}"
exec "\$PY" -m $module "\$@"
EOF
  chmod 0755 "$target"
}
write_launcher codex-manager codex_manager.cli
write_launcher codex-manager-gui codex_manager.gui.app
write_launcher codex-manager-service codex_manager.service
write_launcher codex-manager-trigger codex_manager.trigger
echo "==> Installed launchers in $BIN_DIR"

# 6. User systemd units pointing at the user-local launchers.
mkdir -p "$UNIT_DIR"
STAMP="$(date +%Y%m%d-%H%M%S)"
backup_if_different() {
  local target="$1" source="$2"
  if [ -f "$target" ] && ! cmp -s "$target" "$source"; then
    cp -p "$target" "${target}.bak-${STAMP}"
    echo "    Preserved previous $(basename "$target") as $(basename "$target").bak-${STAMP}"
  fi
}
UNITS_TMP="$TMP/units"
mkdir -p "$UNITS_TMP"
for unit in codex-manager.service codex-manager-trigger.service codex-manager.timer; do
  src_unit="$TMP/extract/usr/lib/systemd/user/$unit"
  [ -f "$src_unit" ] || { echo "Missing unit in package: $unit" >&2; exit 1; }
  sed \
    -e "s#ExecStart=/usr/bin/codex-manager-service run#ExecStart=$BIN_DIR/codex-manager-service run#" \
    -e "s#ExecStart=/usr/bin/codex-manager-trigger#ExecStart=$BIN_DIR/codex-manager-trigger#" \
    -e "s#Documentation=file:///usr/lib/codex-manager/README.md#Documentation=file://$APP_PREFIX/lib/README.md#" \
    "$src_unit" > "$UNITS_TMP/$unit"
  backup_if_different "$UNIT_DIR/$unit" "$UNITS_TMP/$unit"
  install -m 0644 "$UNITS_TMP/$unit" "$UNIT_DIR/$unit"
done
echo "==> Installed user units in $UNIT_DIR"

# 7. Desktop entry and icons.
mkdir -p "$DESKTOP_DIR" "$ICON_SCALABLE_DIR" "$ICON_PNG_DIR"
DESKTOP_TMP="$TMP/codex-manager.desktop"
sed -e "s#^Exec=.*#Exec=$BIN_DIR/codex-manager gui#" \
  "$TMP/extract/usr/share/applications/codex-manager.desktop" > "$DESKTOP_TMP"
backup_if_different "$DESKTOP_DIR/codex-manager.desktop" "$DESKTOP_TMP"
install -m 0644 "$DESKTOP_TMP" "$DESKTOP_DIR/codex-manager.desktop"
install -m 0644 "$TMP/extract/usr/share/icons/hicolor/scalable/apps/codex-manager.svg" "$ICON_SCALABLE_DIR/codex-manager.svg"
if [ -f "$TMP/extract/usr/share/icons/hicolor/256x256/apps/codex-manager.png" ]; then
  install -m 0644 "$TMP/extract/usr/share/icons/hicolor/256x256/apps/codex-manager.png" "$ICON_PNG_DIR/codex-manager.png"
fi
if command -v update-desktop-database >/dev/null 2>&1; then
  update-desktop-database "$DESKTOP_DIR" >/dev/null 2>&1 || true
fi
if command -v gtk-update-icon-cache >/dev/null 2>&1; then
  gtk-update-icon-cache -q -t -f "$HOME/.local/share/icons/hicolor" >/dev/null 2>&1 || true
fi
echo "==> Installed desktop entry and icons"

# 8. Enable and start the user service + timer (never requires root).
if [ "$START" -eq 1 ]; then
  if command -v systemctl >/dev/null 2>&1 && systemctl --user show-environment >/dev/null 2>&1; then
    echo "==> Reloading systemd user manager, enabling and (re)starting service and timer"
    systemctl --user daemon-reload
    systemctl --user enable --now codex-manager.timer
    systemctl --user restart codex-manager.service
    echo "==> Service status:"
    systemctl --user --no-pager --lines=0 status codex-manager.service || true
    echo "==> Timer status:"
    systemctl --user --no-pager list-timers codex-manager.timer || true
  else
    echo "systemd --user is not available in this session; units were installed but not started." >&2
  fi
else
  echo "Skipped starting service/timer (--no-start)."
fi

cat <<EOF

Codex Manager $VERSION installed for user $USER.
  Application code : $APP_PREFIX
  Launchers        : $BIN_DIR/codex-manager, codex-manager-gui, codex-manager-service, codex-manager-trigger
  User units       : $UNIT_DIR/codex-manager.service, codex-manager-trigger.service, codex-manager.timer
  Desktop entry    : $DESKTOP_DIR/codex-manager.desktop
  Application data : $DATA_DIR (settings, history, verified backups)
  Codex files      : untouched by this installer

Launch the desktop app:  codex-manager gui
Check status:            codex-manager status
Uninstall:               $REPO_DIR/scripts/uninstall_user_local.sh
EOF
