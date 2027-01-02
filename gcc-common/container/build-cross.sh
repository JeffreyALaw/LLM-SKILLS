#!/bin/bash -l
# build-cross.sh <target> [gcc configure args...]: build a trunk cross (all-gcc)
# into /home/jlaw/build/<target>-<suffix> (default suffix: triage).
# Runs inside the container through ccache.
SRC_DIR=${GCC_SRC_DIR:-/home/jlaw/src}
BUILD_ROOT=${GCC_BUILD_ROOT:-/home/jlaw/build}
set -eu
t=$1; shift
S=${GCC_SRC_TREE:-$SRC_DIR/gcc}
SUFFIX=${GCC_BUILD_SUFFIX:-triage}
B=$BUILD_ROOT/$t-$SUFFIX
W=${GCC_WORK_DIR:-/home/jlaw/test/triage}
j=$(lscpu -p=core,socket | grep -v '^#' | sort -u | wc -l)
mkdir -p "$B" "$W" && cd "$B"
[ -f Makefile ] || "$S/configure" --target="$t" \
  --enable-languages=c,c++,fortran --with-newlib --without-headers \
  --disable-multilib --disable-nls --disable-bootstrap --without-isl "$@" \
  CFLAGS=-O2 CXXFLAGS=-O2 > configure.log 2>&1
make -j"$j" -l"$j" all-gcc > make.log 2>&1
echo "$(date '+%F %T') BUILD-CROSS $t exit 0" >> "$W/cross-builds.log"
"$B/gcc/xgcc" --version | head -1
