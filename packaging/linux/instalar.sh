#!/bin/sh
# Puts ARGUS in the applications menu of this user (without administrator rights; 0.17.0).
# ARGUS stays where it was extracted: if the folder is moved, run this script again.
set -e
DIR=$(cd "$(dirname "$0")" && pwd)
EXE="$DIR/ARGUS/ARGUS"
if [ ! -x "$EXE" ]; then
    echo "$EXE was not found (was the whole package extracted?)" >&2
    exit 1
fi
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
APPS="$DATA/applications"
ICONS="$DATA/icons/hicolor/256x256/apps"
mkdir -p "$APPS" "$ICONS"
cp "$DIR/argus.png" "$ICONS/argus.png"
cat > "$APPS/argus.desktop" <<EOF
[Desktop Entry]
Type=Application
Name=ARGUS
Comment=PENGEOM geometries and penhan (PENELOPE) input files
Exec="$EXE" %f
Icon=argus
Terminal=false
Categories=Science;Physics;Education;
StartupWMClass=ARGUS
EOF
chmod +x "$APPS/argus.desktop"
if command -v update-desktop-database >/dev/null 2>&1; then
    update-desktop-database "$APPS" >/dev/null 2>&1 || true
fi
echo "ARGUS is now in the applications menu."
echo "To remove it from there: rm \"$APPS/argus.desktop\" \"$ICONS/argus.png\""
