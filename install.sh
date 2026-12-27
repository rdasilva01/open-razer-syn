#!/bin/sh
# Adds Open Razer Syn to your app menu (only for you, no password needed).
#   ./install.sh            add it
#   ./install.sh --remove   take it out again (this folder stays)
set -e
HERE="$(dirname "$(readlink -f "$0")")"
DATA="${XDG_DATA_HOME:-$HOME/.local/share}"
ID=org.openrazersyn.App
DESKTOP="$DATA/applications/$ID.desktop"
ICONS="$DATA/icons/hicolor"
UNITS="${XDG_CONFIG_HOME:-$HOME/.config}/systemd/user"
COMMAND="$HOME/.local/bin/open-razer-syn"

if [ "$1" = "--remove" ]; then
    rm -f "$DESKTOP" "$ICONS"/*/apps/"$ID.png" "$ICONS/scalable/apps/$ID.svg" "$COMMAND"
    for HELPER in open-razer-syn-profiles.service open-razer-syn-buttons.service open-razer-syn-battery-icons.service; do
        [ -f "$UNITS/$HELPER" ] || continue
        systemctl --user disable --now "$HELPER" 2>/dev/null || true
        rm -f "$UNITS/$HELPER"
        systemctl --user daemon-reload 2>/dev/null || true
    done
    echo "Removed from the app menu. Mouse buttons work as usual again, and the profiles and battery icons are gone."
    exit 0
fi

python3 -c "
import sys, gi
gi.require_version('Gtk', '4.0')
from gi.repository import Gtk
sys.exit(Gtk.check_version(4, 10, 0) is not None)" 2>/dev/null || { echo "This app needs GTK 4.10 or newer with Python support: sudo apt install python3-gi python3-gi-cairo gir1.2-gtk-4.0"; exit 1; }
python3 -c "import openrazer.client" 2>/dev/null || echo "Note: OpenRazer isn't installed yet. The app needs it to find your devices."

mkdir -p "$(dirname "$DESKTOP")" "$ICONS" "$(dirname "$COMMAND")"
cp -r "$HERE/open_razer_syn/icons/hicolor/." "$ICONS/"
touch "$ICONS"  # so the desktop notices the new icons
ln -sfn "$HERE/open-razer-syn" "$COMMAND"
cat > "$DESKTOP" <<END
[Desktop Entry]
Type=Application
Name=Open Razer Syn
Comment=Change the settings of your Razer devices
Exec="$HERE/open-razer-syn"
Icon=$ID
Terminal=false
Categories=Settings;HardwareSettings;
Keywords=razer;mouse;keyboard;dpi;polling;lighting;chroma;synapse;
StartupWMClass=$ID
END
update-desktop-database "$(dirname "$DESKTOP")" 2>/dev/null || true
echo "Done. Open Razer Syn is in your app menu."
