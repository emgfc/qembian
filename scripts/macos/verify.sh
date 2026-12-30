#!/bin/bash
# Repeatable offline checks. Requires the built guest and a stopped test clone.
set -euo pipefail
cd "$(dirname "$0")/../.."
clone=${1:-x6-test}
python3 tools/device.py check x6
python3 tools/instance.py check "$clone"
python3 scripts/macos/x6.py probe --instance "$clone"
for test in timer_test transport_test test_display test_driver_imports test_physical_audio test_x6_pcm_edges playback_check; do
    python3 "scripts/macos/$test.py"
done
for test in --gdb-test --driver-test --sensor-test --duplex-test; do
    python3 scripts/macos/smoke.py --instance "$clone" "$test"
done
python3 scripts/macos/smoke.py --instance "$clone" --agent --trace --seconds 65 --screen 62
clang -Wall -Wextra -Werror -framework CoreGraphics scripts/macos/cg_test.c -o build/mac/cg-test
build/mac/cg-test "build/mac/$clone/frame-62.ppm"
