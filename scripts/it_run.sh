#!/bin/sh
# Installs the add-on into an isolated D: test profile and runs one integration case.
#   scripts/it_run.sh <case> [scene.blend]
# Env: IT_SCRIPT (default it_blender.py), IT_PROFILE (profile folder name under D:\TimelapseSpike,
#      default "profile"), IT_ROOT (storage folder used by the test scripts).
set -e
HERE=$(cd "$(dirname "$0")/.." && pwd)
CASE=${1:-model}
SCENE=${2:-/d/TimelapseSpike/scenes/cube.blend}
PROF=${IT_PROFILE:-profile}
EXT=/d/TimelapseSpike/$PROF/extensions/user_default/blender_timelapse
mkdir -p "/d/TimelapseSpike/$PROF/config"
[ -f "/d/TimelapseSpike/$PROF/config/userpref.blend" ] || cp /d/TimelapseSpike/profile/config/userpref.blend "/d/TimelapseSpike/$PROF/config/" 2>/dev/null || true
if [ -z "$IT_NO_COPY" ]; then rm -rf "$EXT"
mkdir -p "$EXT"
cp -r "$HERE/timelapse_addon/." "$EXT/"
find "$EXT" -name __pycache__ -type d -prune -exec rm -rf {} +; fi
export BLENDER_USER_RESOURCES="D:\\TimelapseSpike\\$PROF"
export TEMP='D:\TimelapseSpike\tmp' TMP='D:\TimelapseSpike\tmp'
export IT_CASE=$CASE HARD_CASE=$CASE
"${BLENDER_EXE:-/d/Blender/5/blender.exe}" --enable-event-simulate "$SCENE" --python "$HERE/scripts/${IT_SCRIPT:-it_blender.py}" 2>&1 \
  | grep -E '^IT |^HARD RESULT|^TRACE|Traceback|Error|error|unfreed|Not freed' || true
