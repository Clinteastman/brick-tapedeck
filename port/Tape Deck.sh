#!/bin/sh
# Tape Deck: a cassette front end for Music Assistant. KNULLI lists this under Ports.
APPDIR="$(dirname "$0")/tapedeck"
cd "$APPDIR" || exit 1
export XDG_RUNTIME_DIR="${XDG_RUNTIME_DIR:-/var/run}"
[ -f tapedeck.log ] && mv -f tapedeck.log tapedeck.prev.log
python3 -u -B main.py <&0 > tapedeck.log 2>&1 &
APP=$!
trap 'kill -TERM $APP 2>/dev/null' TERM INT HUP  # so a stop from KNULLI reaches the app itself
wait $APP
CODE=$?
while kill -0 $APP 2>/dev/null; do
    wait $APP
    CODE=$?
done
rm -f /var/run/battery-saver/tapedeck.pause  # so a crash never keeps the Brick awake
[ -x /usr/bin/knulli-brightness ] && /usr/bin/knulli-brightness dispon >/dev/null 2>&1  # or leaves the screen dark
# and the LEDs are yours again after a crash, or if it could not do that itself (code 4)
[ $CODE -ne 0 ] && python3 -B -c 'from tapedeck.leds import Leds; Leds().give_back()' >/dev/null 2>&1
[ $CODE -eq 4 ] && CODE=0
exit $CODE
