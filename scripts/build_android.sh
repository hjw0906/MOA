#!/usr/bin/env bash
set -euo pipefail
echo "=== Building MOA Android App (.apk) ==="
cd "$(dirname "$0")/../mobile/android"
gradle assembleDebug assembleRelease --no-daemon
echo "Build succeeded:"
ls -lh app/build/outputs/apk/debug/*.apk app/build/outputs/apk/release/*.apk
