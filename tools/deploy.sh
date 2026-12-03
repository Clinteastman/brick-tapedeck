#!/bin/sh
# Copies Tape Deck to the Brick's Ports folder. Run from Git Bash:  sh tools/deploy.sh
# Set BRICK_SSH to your own ssh command if you need a key or another user.
# It never sends or deletes token.txt, cloudflare.txt, config.json or state.json.
set -eu
cd "$(dirname "$0")/.."
BRICK="${BRICK_SSH:-ssh root@knulli.local}"
PORTS=/userdata/roms/ports
tar -cf - --exclude=__pycache__ main.py tapedeck fakeserver art README.md LICENSE LICENSE-APACHE.txt NOTICE |
    $BRICK "mkdir -p $PORTS/tapedeck && tar -xof - -C $PORTS/tapedeck"
$BRICK "cat > $PORTS/tapedeck/uninstall" < port/uninstall
$BRICK "cat > '$PORTS/Tape Deck.sh' && chmod +x '$PORTS/Tape Deck.sh' $PORTS/tapedeck/uninstall" < "port/Tape Deck.sh"
for tool in sendspin-cli cloudflared voice/cactus voice/whistle.cact; do
    if [ -f "vendor/$tool" ]; then
        $BRICK "mkdir -p $PORTS/tapedeck/vendor/voice && cat > $PORTS/tapedeck/vendor/$tool && chmod +x $PORTS/tapedeck/vendor/$tool" < "vendor/$tool"
    fi
done
echo "Copied to the Brick."
