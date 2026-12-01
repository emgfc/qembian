#!/usr/bin/env bash
# After booting a Syborg phone, check whether the kernel can supply secure random bytes.
# Run with the matching ROM build's symbols and SYBORG_DEVICE profile.
set -euo pipefail

if [[ $# -ne 1 ]]; then
    echo "Usage: SYBORG_DEVICE=ID $0 GDB_PORT" >&2
    exit 2
fi

root=$(cd "$(dirname "$0")/.." && pwd)
symbols=$(python3 "$root/tools/ksyms.py")
result=$("${GDB:-gdb}" -nx -batch \
    -ex 'set architecture arm' \
    -ex 'set confirm off' \
    -ex "$symbols" \
    -ex "target remote 127.0.0.1:$1" \
    -ex 'printf "SecureRNG ready: %d\n", SecureRNG->iRNGSecure' \
    -ex 'detach')
printf '%s\n' "$result"
[[ "$result" == *$'\nSecureRNG ready: 1\n'* ]]
