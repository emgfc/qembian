#!/bin/bash
# Source packages only. Never fetch firmware or a proprietary SDK.
set -euo pipefail
cd "$(dirname "$0")/../.."
mkdir -p downloads/mac
tmp=$(mktemp -d downloads/mac/.fetch.XXXXXX)
trap 'rm -rf "$tmp"' EXIT
fetch() {
    local file=$1 url=$2 hash=$3
    if [ ! -e "$file" ]; then
        curl --proto '=https' --proto-redir '=https' -fLsS --retry 2 "$url" -o "$tmp/archive"
        printf '%s  %s\n' "$hash" "$tmp/archive" | shasum -a 256 -c -
        mv -n "$tmp/archive" "$file"
    fi
    printf '%s  %s\n' "$hash" "$file" | shasum -a 256 -c -
}
while read -r kind name url revision _; do
    case "$kind:$name" in
        file:qemu-[0-9]*.tar.xz)
            fetch "downloads/$name" "$url" "$revision" ;;
        git:oss.FCL.sf.os.kernelhwsrv|git:oss.FCL.sf.adapt.Qemu)
            file="downloads/$name-$revision.zip"
            hash=$(awk -v f="$file" '$2 == f {print $1}' scripts/macos/sources.sha256)
            fetch "$file" "${url%.git}/archive/$revision.zip" "$hash" ;;
    esac
done < sources.lock
while read -r name url; do
    file="downloads/mac/$name"
    hash=$(awk -v f="$file" '$2 == f {print $1}' scripts/macos/sources.sha256)
    fetch "$file" "$url" "$hash"
done <<'ARCHIVES'
dtc-1.7.2.tar.gz https://codeload.github.com/dgibson/dtc/tar.gz/refs/tags/v1.7.2
glib-2.88.3.tar.xz https://download.gnome.org/sources/glib/2.88/glib-2.88.3.tar.xz
libslirp-4.9.1.tar.bz2 https://gitlab.freedesktop.org/slirp/libslirp/-/archive/v4.9.1/libslirp-v4.9.1.tar.bz2
ninja-1.13.2.tar.gz https://codeload.github.com/ninja-build/ninja/tar.gz/refs/tags/v1.13.2
pixman-0.46.4.tar.xz https://www.cairographics.org/releases/pixman-0.46.4.tar.xz
pkgconf-3.0.9.tar.gz https://distfiles.ariadne.space/pkgconf/pkgconf-3.0.9.tar.gz
ARCHIVES
