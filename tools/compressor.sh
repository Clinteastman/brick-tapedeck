#!/bin/sh
# Installs or removes the Brick's compressor_off service. Run from Git Bash:
#   sh tools/compressor.sh install
#   sh tools/compressor.sh undo
set -eu
cd "$(dirname "$0")/.."
BRICK="${BRICK_SSH:-ssh root@knulli.local}"
S=/userdata/system/services/compressor_off
D=/userdata/system/compressor_off
case "${1:-}" in
    install)
        $BRICK "command -v knulli-services >/dev/null && grep -q '^0f0:' /sys/kernel/debug/regmap/codec/registers" </dev/null ||
            { echo "STOP: this Brick is not what I expected. Nothing changed."; exit 1; }
        $BRICK "[ ! -f $S ] || bash $S stop; mkdir -p $D" </dev/null
        $BRICK "cat > $D/compressor_off.py" < brick/compressor_off.py
        $BRICK "cat > $S && chmod +x $S && knulli-services enable compressor_off && bash $S start && sleep 1 && bash $S status" < brick/compressor_off
        ;;
    undo)
        $BRICK "knulli-services disable compressor_off; [ ! -f $S ] || bash $S stop; rm -f $S $D/compressor_off.py; rmdir $D 2>/dev/null || true" </dev/null
        echo "Removed. The compressor comes back by itself the next time something plays."
        exit 0
        ;;
    *) echo "use: sh tools/compressor.sh install | undo"; exit 1 ;;
esac
