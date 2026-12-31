#!/bin/bash
# Offline native build from the pinned archives in downloads/ and downloads/mac/.
set -euo pipefail
[ "$(uname -s)" = Darwin ] || { echo 'Requires macOS' >&2; exit 1; }
PYTHON="$(command -v python3)"
source "$(dirname "$0")/env.sh"
cd "$ROOT"
mkdir -p "$MAC/src" "$PREFIX/bin" build/qemu-modern
shasum -a 256 -c scripts/macos/sources.sha256
archive=$(awk '$1=="file" && $2 ~ /^qemu-[0-9].*tar.xz$/ {print $2; exit}' sources.lock)
digest=$(awk -v n="$archive" '$2==n {print $4}' sources.lock)
printf '%s  %s\n' "$digest" "downloads/$archive" | shasum -a 256 -c -
src="$ROOT/build/qemu-modern/${archive%.tar.xz}"
if [ ! -d "$src" ]; then tar -xf "downloads/$archive" -C build/qemu-modern; fi
while read -r digest a; do
    [[ "$a" == downloads/mac/*.tar.* ]] || continue
    top=$(tar -tf "$a" | awk -F/ 'NR == 1 {print $1}')
    if [ ! -d "$MAC/src/$top" ]; then tar -xf "$a" -C "$MAC/src"; fi
done < scripts/macos/sources.sha256
if [ ! -x "$PREFIX/bin/ninja" ]; then
    (cd "$MAC"/src/ninja-* && cmake -B out -DBUILD_TESTING=OFF -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX="$PREFIX" -DCMAKE_CXX_FLAGS="-Wno-error" &&
        cmake --build out --target install -j6)
fi
if [ ! -x "$PREFIX/bin/pkgconf" ]; then
    (cd "$MAC"/src/pkgconf-* && ./configure --prefix="$PREFIX" && make -j6 install)
fi
ln -sfn pkgconf "$PREFIX/bin/pkg-config"
if [ ! -x "$MAC/env/bin/python3" ]; then "$PYTHON" -m venv "$MAC/env"; fi
py="$MAC/env/bin/python3"
"$py" -m pip install --no-index "$src"/python/wheels/*.whl
if ! "$py" -c 'import setuptools, packaging, wheel' 2>/dev/null; then
    stdlib=$("$PYTHON" -c 'import sysconfig; print(sysconfig.get_path("stdlib"))')
    wheel=("$stdlib"/test/wheeldata/setuptools-*.whl)
    [ -f "${wheel[0]}" ] || { echo "Install setuptools, wheel and packaging in $MAC/env" >&2; exit 1; }
    "$py" -m pip install --no-index "${wheel[0]}"
    (cd "$MAC"/env/lib/python*/site-packages
     for name in setuptools/_vendor/{wheel,packaging}*; do
         if [ ! -e "$(basename "$name")" ]; then ln -s "$name" .; fi
     done)
    "$py" -c 'import setuptools, packaging, wheel'
fi
bash scripts/macos/libs.sh
bash scripts/macos/qemu.sh
"$PYTHON" scripts/macos/kernel.py
