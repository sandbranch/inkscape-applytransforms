#!/bin/sh
# Install the extension for the current user by symlinking it into
# Inkscape's user extensions folder (the Flatpak's if installed, else
# ~/.config/inkscape/extensions). --uninstall removes it.
set -eu
repo=$(cd "$(dirname "$0")/.." && pwd)
if [ -n "${INKSCAPE_EXTENSIONS_DIR:-}" ]; then
    dir=$INKSCAPE_EXTENSIONS_DIR
elif flatpak info org.inkscape.Inkscape >/dev/null 2>&1; then
    dir=$HOME/.var/app/org.inkscape.Inkscape/config/inkscape/extensions
else
    dir=${XDG_CONFIG_HOME:-$HOME/.config}/inkscape/extensions
fi
dest=$dir/applytransform
if [ "${1:-}" = --uninstall ]; then
    rm -rf "$dest"
    echo "removed $dest"
    exit 0
fi
mkdir -p "$dest"
for f in applytransform.inx applytransform.py; do
    ln -sf "$repo/$f" "$dest/$f"
done
echo "installed into $dest (restart Inkscape): Extensions > Modify Path > Apply Transform"
