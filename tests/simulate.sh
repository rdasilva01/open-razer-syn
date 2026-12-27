#!/bin/bash
# Runs a command against simulated Razer devices, on a private session that never touches real ones.
#   OPENRAZER_SOURCE=~/openrazer tests/simulate.sh "razerviperv3prosewireless razerbasiliskv3" python3 tests/test_app.py
[ -f "$OPENRAZER_SOURCE/scripts/create_fake_device.py" ] || { echo "Set OPENRAZER_SOURCE to a folder with the OpenRazer source code."; exit 1; }
export HERE=$(dirname "$(readlink -f "$0")") W=$(mktemp -d) DEVICES="$1"; shift
trap 'chmod -R u+rwX "$W"; rm -rf "$W"' EXIT  # the simulated files are read-only
mkdir -p "$W"/{test,run,log,bin,home/.config/openrazer}
# The app may not start or stop real background programs: this only writes down what it asked for.
printf '#!/bin/sh\necho "$*" >>"%s/systemctl.log"\n' "$W" >"$W/bin/systemctl"; chmod +x "$W/bin/systemctl"
cp "$OPENRAZER_SOURCE/daemon/resources/razer.conf" "$W/home/.config/openrazer/"
dbus-run-session --config-file="$HERE/simulated-bus.conf" -- bash -c '
export PATH=$W/bin:$PATH SYN_SYSTEMCTL=$W/systemctl.log HOME=$W/home XDG_CONFIG_HOME=$W/home/.config GTK_A11Y=none SYN_PERSISTENCE=$W/persistence.conf
python3 "$OPENRAZER_SOURCE/scripts/create_fake_device.py" --dest "$W/test" --non-interactive $DEVICES </dev/null >"$W/fake.log" 2>&1 & FAKE=$!
sleep 1
export SYN_START="openrazer-daemon -F --run-dir $W/run --log-dir $W/log --persistence $W/persistence.conf --config $W/home/.config/openrazer/razer.conf --test-dir $W/test"
$SYN_START >"$W/daemon.log" 2>&1 &
export SYN_DAEMON=$!
for i in $(seq 40); do
    gdbus call --session --dest org.freedesktop.DBus --object-path /org/freedesktop/DBus --method org.freedesktop.DBus.NameHasOwner org.razer | grep -q true && break
    sleep .25
done
"$@"; RESULT=$?
kill $SYN_DAEMON $FAKE 2>/dev/null
exit $RESULT' _ "$@"
