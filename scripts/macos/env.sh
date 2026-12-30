# Source this file from bash, or from a build script.
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)"
MAC="$ROOT/build/mac"
PREFIX="$MAC/prefix"
BREW="$(brew --prefix)"
export PATH="$PREFIX/bin:$MAC/env/bin:$BREW/opt/gettext/bin:$PATH"
export PKG_CONFIG_PATH="$PREFIX/lib/pkgconfig:$PREFIX/share/pkgconfig:$BREW/opt/libffi/lib/pkgconfig:$BREW/lib/pkgconfig:$BREW/share/pkgconfig"
export PIP_DISABLE_PIP_VERSION_CHECK=1 PIP_NO_CACHE_DIR=1
export CC=clang CXX=clang++
export CFLAGS="-I$BREW/opt/gettext/include -I$PREFIX/include"
export CXXFLAGS="$CFLAGS"
export LDFLAGS="-L$BREW/opt/gettext/lib -L$PREFIX/lib"
