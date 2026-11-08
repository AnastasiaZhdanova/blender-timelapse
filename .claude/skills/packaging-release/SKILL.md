---
name: packaging-release
description: How to package and distribute the Blender timelapse add-on as a Blender Extension, including manifest and permissions, building and installing the zip, platform support, bundling or locating ffmpeg and its licensing consequences, versioning, and the release checklist. Use this skill in Phase 4, when preparing a build for the owner to install, or when deciding what ships with the add-on.
---

# Packaging and release

## Extension
- `blender_manifest.toml` with id, name, version, `blender_version_min` (proposal 4.2.0),
  license `SPDX:GPL-3.0-or-later`, and permissions: file write (reason: session data and
  video export). No network permission. Verify current manifest fields in the docs.
- Build the zip with Blender's extension build command; install with Install from Disk.
  Keep the version in the manifest and in `core` identical; the session format has its
  own version number with migration code.
- Publishing to the official Extensions platform is out of scope unless the owner asks;
  if so, review the platform's guidelines first (permissions, bundled binaries, licensing).

## Platforms
Windows x64 first. Wheels or binaries must be declared per platform in the manifest if
bundled. macOS and Linux later: screenshot or window capture differences, GPU encoder
availability (VideoToolbox on macOS), path conventions.

## ffmpeg
- Preferred: a bundled ffmpeg through an extension wheel, or a user-provided binary.
- `libx264` and `libx265` are GPL. Bundling a GPL build obliges GPL compliance for what is
  distributed (source offer, license text); the add-on itself is GPL already, which helps,
  but present the tradeoff and the size cost to the owner before bundling. Alternative:
  an LGPL build with hardware encoders only.
- Pin the exact build and record its checksum and source in the docs.

## Release checklist
Version bump and changelog; clean-profile install test (no ffmpeg on PATH); test on the
minimum Blender version and the newest stable; 30-minute soak; enable/disable x 50;
export at 1080p and 4K; scene-unchanged check; `verify_no_c_writes` run; uninstall test
(session data stays unless the owner deletes it).
