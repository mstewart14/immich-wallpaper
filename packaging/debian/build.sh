#!/usr/bin/env bash
# Builds immich-wallpaper_<version>_all.deb from the repo root.
# Usage: packaging/debian/build.sh [version]
set -euo pipefail

VERSION="${1:-1.0.0}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
REPO_ROOT="$(cd "$HERE/../.." && pwd)"
BUILD_DIR="$(mktemp -d)"
PKG_DIR="$BUILD_DIR/immich-wallpaper_${VERSION}_all"

mkdir -p "$PKG_DIR/DEBIAN" "$PKG_DIR/usr/share/immich-wallpaper/assets" \
         "$PKG_DIR/usr/bin" "$PKG_DIR/etc/xdg/autostart" \
         "$PKG_DIR/usr/share/applications" \
         "$PKG_DIR/usr/share/icons/hicolor/256x256/apps"

# The web settings page (config_ui.py, index.html) is for platforms without
# GTK and is deliberately not installed on Linux.
cp "$REPO_ROOT/rotate.py" "$REPO_ROOT/tray_app.py" \
   "$REPO_ROOT/settings_window.py" "$REPO_ROOT/settings_service.py" \
   "$REPO_ROOT/settings.py" "$REPO_ROOT/immich_api.py" "$REPO_ROOT/desktops.py" \
   "$REPO_ROOT/layout.py" "$REPO_ROOT/screens.py" "$REPO_ROOT/compose.py" \
   "$PKG_DIR/usr/share/immich-wallpaper/"
cp "$REPO_ROOT/assets/immich-flower.png" "$REPO_ROOT/assets/app-icon.png" \
   "$PKG_DIR/usr/share/immich-wallpaper/assets/"
cp "$REPO_ROOT/assets/app-icon.png" "$PKG_DIR/usr/share/icons/hicolor/256x256/apps/immich-wallpaper.png"
# Wayland matches the window to this entry by its name (the GTK app id).
cp "$REPO_ROOT/packaging/io.github.mstewart14.ImmichWallpaper.desktop" "$PKG_DIR/usr/share/applications/"

declare -A entry_points=([tray]=tray_app.py [config]=settings_window.py [rotate]=rotate.py)
for name in "${!entry_points[@]}"; do
cat > "$PKG_DIR/usr/bin/immich-wallpaper-$name" <<EOF
#!/bin/sh
exec python3 /usr/share/immich-wallpaper/${entry_points[$name]} "\$@"
EOF
done
chmod 755 "$PKG_DIR"/usr/bin/*

cat > "$PKG_DIR/etc/xdg/autostart/immich-wallpaper-tray.desktop" <<'EOF'
[Desktop Entry]
Type=Application
Name=Immich Wallpaper Tray
Comment=Status icon and controls for the Immich wallpaper rotator
Exec=immich-wallpaper-tray
Icon=immich-wallpaper
Terminal=false
Categories=Utility;
X-GNOME-Autostart-enabled=true
EOF

INSTALLED_SIZE=$(du -sk "$PKG_DIR" | cut -f1)

cat > "$PKG_DIR/DEBIAN/control" <<EOF
Package: immich-wallpaper
Version: $VERSION
Section: utils
Priority: optional
Architecture: all
Installed-Size: $INSTALLED_SIZE
Depends: python3 (>= 3.8), python3-pil, python3-pystray, python3-gi, gir1.2-gtk-3.0, gir1.2-ayatanaappindicator3-0.1, x11-xserver-utils, x11-utils
Recommends: kdialog | zenity
Maintainer: mstewart14 <46582721+mstewart14@users.noreply.github.com>
Homepage: https://github.com/mstewart14/immich-wallpaper
Description: Rotate desktop wallpaper from a self-hosted Immich library
 Pulls random photos from a configured Immich server (optionally filtered
 by album or person), sets them as the desktop wallpaper, and keeps a
 bounded number of recent images on disk with back/forward history. Ships
 a native settings window and a system tray icon for status and
 quick controls. Supports KDE Plasma and XFCE.
EOF

OUT="$REPO_ROOT/immich-wallpaper_${VERSION}_all.deb"
dpkg-deb --build --root-owner-group "$PKG_DIR" "$OUT"
echo "Built: $OUT"
