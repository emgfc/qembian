#!/bin/bash
# Syborg on Cocoa with optional Metal framebuffer presentation.
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$ROOT"
name=$(awk '$1=="file" && $2 ~ /^qemu-[0-9].*tar.xz$/ {print $2; exit}' sources.lock)
sha=$(awk -v a="$name" '$2==a {print $4}' sources.lock)
printf '%s  %s\n' "$sha" "downloads/$name" | shasum -a 256 -c -
top="$ROOT/build/qemu-modern"
src="$top/${name%.tar.xz}"
mkdir -p "$top/darwin" "$ROOT/build/logs"
if [ ! -d "$src" ]; then tar -xf "downloads/$name" -C "$top"; fi
for p in patches/qemu-modern/*.patch; do
    case "$p" in */0010-avrec-*) continue ;; esac
    grep -qxF "$(basename "$p")" "$src/.syborg-patches" 2>/dev/null && continue
    patch -s -f -N -d "$src" -p1 < "$p"
    basename "$p" >> "$src/.syborg-patches"
done
python3 scripts/macos/cocoa.py "$src"
python3 - "$src" <<'PY'
import sys,shutil
from pathlib import Path
d=Path(sys.argv[1])/'hw/arm'
sources=[]
for p in sorted(Path('src/qemu-syborg/hw/arm').glob('syborg*')):
    if p.name=='syborg_gl.c' or p.suffix not in ('.c','.h','.inc'): continue
    if not (d/p.name).exists() or (d/p.name).read_bytes()!=p.read_bytes(): shutil.copyfile(p,d/p.name)
    if p.suffix=='.c': sources.append(p.name)
k=d/'Kconfig'
if 'config SYBORG' not in k.read_text():
    with k.open('a') as f: f.write('\nconfig SYBORG\n    bool\n    default y\n    depends on TCG && ARM\n    select PTIMER\n')
m=d/'meson.build'
lines=[l for l in m.read_text().splitlines() if 'CONFIG_SYBORG' not in l]
lines.insert(1,"arm_common_ss.add(when: 'CONFIG_SYBORG', if_true: files(%s))" % ', '.join(map(repr,sources)))
data='\n'.join(lines)+'\n'
if data!=m.read_text(): m.write_text(data)
PY
cd "$top/darwin"
if [ ! -f build.ninja ]; then
    "$src/configure" --prefix="$top/install" --target-list=arm-softmmu \
        --disable-download --disable-docs --disable-werror --disable-plugins \
        --disable-gtk --disable-sdl --disable-hvf --disable-vnc --disable-opengl \
        --enable-tcg --enable-cocoa --enable-coreaudio --enable-slirp --enable-pixman \
        --enable-fdt=system --disable-rust --disable-tools --disable-user \
        --extra-cflags="-DSYBORG_NO_FFMPEG -DSYBORG_NO_HOST_GL $CFLAGS" \
        --extra-ldflags="$LDFLAGS" --python="$MAC/env/bin/python3"
fi
ninja -j "${JOBS:-6}" qemu-system-arm
./qemu-system-arm -machine help | grep '^syborg '
./qemu-system-arm -audiodev help | grep coreaudio
mkdir -p "$top/install/bin"
ln -sfn ../../darwin/qemu-system-arm "$top/install/bin/qemu-system-arm"
