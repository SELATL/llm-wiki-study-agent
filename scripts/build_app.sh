#!/bin/bash
# Build a local macOS launcher. The installed bundle stores the project path.
set -euo pipefail
HERE="$(cd "$(dirname "$0")" && pwd -P)"
NAME="$("$HERE/launcher.sh" app-name)"
[[ "$NAME" != */* && -n "$NAME" ]] || { echo 'Invalid APP_NAME' >&2; exit 1; }
APP="${1:-/Applications/$NAME.app}"
[[ "$APP" == *.app ]] || { echo 'Expected an .app destination' >&2; exit 1; }
WORK="$(mktemp -d)"
trap 'rm -rf "$WORK"' EXIT
BUNDLE="$WORK/StudyAgent.app"
osacompile -l JavaScript -o "$BUNDLE" "$HERE/StudyAgent.js"
PLIST="$BUNDLE/Contents/Info.plist"
plutil -replace StudyProjectRoot -string "$(dirname "$HERE")" "$PLIST"
plutil -replace CFBundleIdentifier -string "$("$HERE/launcher.sh" bundle-id)" "$PLIST"
ICNS="$HERE/$("$HERE/launcher.sh" app-icon)"
if [ -f "$ICNS" ]; then
  cp "$ICNS" "$BUNDLE/Contents/Resources/applet.icns"
  plutil -replace CFBundleIconFile -string applet "$PLIST"
  plutil -remove CFBundleIconName "$PLIST" 2>/dev/null || true
  rm -f "$BUNDLE/Contents/Resources/Assets.car"
fi
codesign --force --sign - "$BUNDLE"
codesign --verify --strict "$BUNDLE"
if [ -e "$APP" ]; then
  echo "Destination already exists. Move the previous app aside first: $APP" >&2
  exit 1
fi
mv "$BUNDLE" "$APP"
echo "built $APP"
