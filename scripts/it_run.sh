#!/bin/sh
# Installs the add-on into the isolated D: test profile and runs one integration case.
#   scripts/it_run.sh model|sculpt|toggle|resume1|resume2 [scene.blend]
set -e
HERE=$(cd "$(dirname "$0")/.." && pwd)
CASE=${1:-model}
SCENE=${2:-/d/TimelapseSpike/scenes/cube.blend}
EXT=/d/TimelapseSpike/profile/extensions/user_default/blender_timelapse
rm -rf "$EXT"
mkdir -p "$EXT"
cp -r "$HERE/timelapse_addon/." "$EXT/"
find "$EXT" -name __pycache__ -type d -prune -exec rm -rf {} +
export BLENDER_USER_RESOURCES='D:\TimelapseSpike\profile'
export TEMP='D:\TimelapseSpike\tmp' TMP='D:\TimelapseSpike\tmp'
export IT_CASE=$CASE HARD_CASE=$CASE
"${BLENDER_EXE:-/d/Blender/5/blender.exe}" --enable-event-simulate "$SCENE" --python "$HERE/scripts/${IT_SCRIPT:-it_blender.py}" 2>&1 \
  | grep -E '^IT |^HARD RESULT|^TRACE|Traceback|Error|error|unfreed|Not freed' || true
