#!/bin/bash
set -euo pipefail
source "$(dirname "$0")/env.sh"
cd "$MAC"
build_lib() {
  local name=$1 dir=$2
  shift 2
  if [ ! -f "out-$name/build.ninja" ]; then
    meson setup "out-$name" "$dir" --prefix "$PREFIX" --libdir lib --wrap-mode=nofallback --buildtype release "$@"
  fi
  ninja -C "out-$name" -j6 install
}
build_lib glib src/glib-* -Dtests=false -Dnls=disabled -Dintrospection=disabled -Dlibmount=disabled -Dsysprof=disabled -Ddocumentation=false
build_lib pixman src/pixman-* -Dtests=disabled -Ddemos=disabled
build_lib dtc src/dtc-* -Dtests=false -Dtools=false -Dpython=disabled
build_lib slirp src/libslirp-*
