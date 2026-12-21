#!/usr/bin/env bash
# Build the native Debian package for Codex Manager without needing root.
# Output: dist/codex-manager_<version>_all.deb
set -euo pipefail

ROOT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT_DIR"

PKG="codex-manager"
VERSION="$(sed -n 's/^__version__ = "\(.*\)"/\1/p' src/codex_manager/__init__.py)"
if [ -z "$VERSION" ]; then
  echo "Could not determine version" >&2
  exit 1
fi

BUILD_ROOT="$ROOT_DIR/build/deb-root"
STAGE="$BUILD_ROOT/pkgroot"
DIST="$ROOT_DIR/dist"
OUTPUT="$DIST/${PKG}_${VERSION}_all.deb"

rm -rf "$BUILD_ROOT"
mkdir -p "$STAGE/DEBIAN" \
  "$STAGE/usr/bin" \
  "$STAGE/usr/lib/$PKG/src" \
  "$STAGE/usr/lib/systemd/user" \
  "$STAGE/usr/share/applications" \
  "$STAGE/usr/share/icons/hicolor/scalable/apps" \
  "$STAGE/usr/share/icons/hicolor/256x256/apps" \
  "$STAGE/usr/share/doc/$PKG" \
  "$DIST"

# Application source (Python package; stdlib + PySide6 only).
cp -a src/codex_manager "$STAGE/usr/lib/$PKG/src/"
find "$STAGE/usr/lib/$PKG/src" -type d -name '__pycache__' -prune -exec rm -rf {} +
find "$STAGE/usr/lib/$PKG/src" -type f -name '*.pyc' -delete
cp pyproject.toml "$STAGE/usr/lib/$PKG/"
cp README.md "$STAGE/usr/lib/$PKG/README.md"

# Launchers (system interpreter + system payload).
write_launcher() {
  local name="$1" module="$2"
  cat > "$STAGE/usr/bin/$name" <<EOF
#!/bin/sh
# Codex Manager launcher installed by the codex-manager Debian package.
export PYTHONPATH="/usr/lib/$PKG/src\${PYTHONPATH:+:\$PYTHONPATH}"
exec /usr/bin/python3 -m $module "\$@"
EOF
  chmod 0755 "$STAGE/usr/bin/$name"
}
write_launcher codex-manager codex_manager.cli
write_launcher codex-manager-gui codex_manager.gui.app
write_launcher codex-manager-service codex_manager.service
write_launcher codex-manager-trigger codex_manager.trigger

# Desktop entry, icons and user systemd units.
install -m 0644 packaging/desktop/codex-manager.desktop "$STAGE/usr/share/applications/codex-manager.desktop"
install -m 0644 packaging/icons/codex-manager.svg "$STAGE/usr/share/icons/hicolor/scalable/apps/codex-manager.svg"
if [ -f packaging/icons/codex-manager-256.png ]; then
  install -m 0644 packaging/icons/codex-manager-256.png "$STAGE/usr/share/icons/hicolor/256x256/apps/codex-manager.png"
fi
install -m 0644 packaging/systemd/codex-manager.service "$STAGE/usr/lib/systemd/user/codex-manager.service"
install -m 0644 packaging/systemd/codex-manager-trigger.service "$STAGE/usr/lib/systemd/user/codex-manager-trigger.service"
install -m 0644 packaging/systemd/codex-manager.timer "$STAGE/usr/lib/systemd/user/codex-manager.timer"

# Documentation.
install -m 0644 README.md "$STAGE/usr/share/doc/$PKG/README.md"
if [ -f LICENSE ]; then install -m 0644 LICENSE "$STAGE/usr/share/doc/$PKG/LICENSE"; fi
install -m 0644 packaging/debian/copyright "$STAGE/usr/share/doc/$PKG/copyright"
{
  echo "$PKG ($VERSION) unstable; urgency=medium"
  echo
  echo "  * Release $VERSION: native Codex Manager desktop client, maintenance"
  echo "    daemon, user timer, verified backups, transactional updates and"
  echo "    redacted diagnostics."
  echo
  echo " -- Codex Manager contributors <noreply@localhost>  $(date -u -R)"
} > "$STAGE/usr/share/doc/$PKG/changelog.Debian"
gzip -9 -n "$STAGE/usr/share/doc/$PKG/changelog.Debian"

# Control metadata.
INSTALLED_SIZE="$(du -sk "$STAGE" | cut -f1)"
cat > "$STAGE/DEBIAN/control" <<EOF
Package: $PKG
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Maintainer: Codex Manager contributors <noreply@localhost>
Installed-Size: $INSTALLED_SIZE
Depends: python3 (>= 3.11), python3-pyside6.qtwidgets, python3-pyside6.qtsvg, libnotify-bin
Recommends: libgl1, desktop-file-utils
Homepage: https://localhost/codex-manager
Description: native desktop manager for the Codex CLI environment
 Codex Manager monitors and maintains a user's local Codex configuration
 using the native Codex App Server protocol and the existing ChatGPT
 subscription authentication.
 .
 It provides a PySide6 desktop client with eleven workspaces, an optional
 user-level background maintenance service and timer, verified backups,
 transactional configuration edits with rollback, measured usage reporting
 and redacted diagnostics. It never requires root, never opens a network
 listener and never stores credentials, account identifiers or prompts.
EOF
chmod 0644 "$STAGE/DEBIAN/control"
(cd "$STAGE" && find . -type f ! -path './DEBIAN/*' -print0 | sort -z | xargs -0 md5sum | sed 's#  \./#  #') > "$STAGE/DEBIAN/md5sums"
chmod 0644 "$STAGE/DEBIAN/md5sums"

dpkg-deb --root-owner-group --build "$STAGE" "$OUTPUT" >/dev/null
echo "Built: $OUTPUT"
sha256sum "$OUTPUT"
dpkg-deb --info "$OUTPUT" | sed -n '1,25p'
