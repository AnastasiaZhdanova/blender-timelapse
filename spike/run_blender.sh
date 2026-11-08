#!/bin/sh
# Runs Blender with the isolated D: profile and temp. Usage: run_blender.sh [blender args...]
export BLENDER_USER_RESOURCES='D:\TimelapseSpike\profile'
export TEMP='D:\TimelapseSpike\tmp'
export TMP='D:\TimelapseSpike\tmp'
exec "${BLENDER_EXE:-/d/Blender/5/blender.exe}" "$@"
