#!/bin/bash
# Double-click in Finder after the offline build. This session is disposable.
set -euo pipefail
cd "$(dirname "$0")/../.."
export PATH="/opt/homebrew/bin:/usr/local/bin:$PATH"
printf '%s\n' 'Starting a temporary Nokia X6. Allow around 30 seconds for first setup.' \
  'Click on the phone screen. F8 opens Menu. Type quit in this window to stop.' \
  'Network and audio are off. Changes to these test drives are discarded at exit.'
exec python3 scripts/macos/smoke.py --instance x6-test --metal --console --seconds 0.25
