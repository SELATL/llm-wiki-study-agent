#!/bin/bash
# Converts a PNG into a macOS .icns (default: generated_images/avatar.png -> scripts/StudyAgent.icns).
# A non-square image is centred on a transparent square first, keeping its aspect ratio.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd -P)"
ROOT="$(dirname "$HERE")"
SRC="${1:-$ROOT/generated_images/avatar.png}"
OUT="${2:-$HERE/StudyAgent.icns}"
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT

[ -f "$SRC" ] || { echo "no such image: $SRC" >&2; exit 1; }
w="$(sips -g pixelWidth "$SRC" | awk '/pixelWidth/ {print $2}')"
h="$(sips -g pixelHeight "$SRC" | awk '/pixelHeight/ {print $2}')"
SQUARE="$WORK/square.png"
if [ "$w" = "$h" ]; then
  sips -s format png "$SRC" --out "$SQUARE" >/dev/null
else
  # sips pads with opaque black, so the transparent padding uses Pillow from the project venv.
  "$ROOT/.venv/bin/python" - "$SRC" "$SQUARE" <<'EOF'
import sys
from PIL import Image
img = Image.open(sys.argv[1]).convert('RGBA')
side = max(img.size)
canvas = Image.new('RGBA', (side, side), (0, 0, 0, 0))
canvas.paste(img, ((side - img.width) // 2, (side - img.height) // 2))
canvas.save(sys.argv[2])
EOF
fi

SET="$WORK/StudyAgent.iconset"
mkdir "$SET"
for size in 16 32 128 256 512; do
  sips -z "$size" "$size" "$SQUARE" --out "$SET/icon_${size}x${size}.png" >/dev/null
  sips -z $((size * 2)) $((size * 2)) "$SQUARE" --out "$SET/icon_${size}x${size}@2x.png" >/dev/null
done
iconutil -c icns "$SET" -o "$OUT"
echo "built $OUT from $SRC (${w}x${h})"
