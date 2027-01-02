#!/bin/bash -l
# build-bu.sh <target> [gcc configure args...]: binutils-backed trunk cross, for PRs that depend on
# assembler features detected at configure time (HAVE_AS_*, TOC, sections).
# Binutils from /home/jlaw/src/binutils-gdb into /home/jlaw/build/<t>-binutils
# (installed in .../install), gcc all-gcc into /home/jlaw/build/<t>-bu-<suffix>
# configured --with-as/--with-ld.  Not archived.
SRC_DIR=${GCC_SRC_DIR:-/home/jlaw/src}
BUILD_ROOT=${GCC_BUILD_ROOT:-/home/jlaw/build}
set -eu
t=$1 S=$SRC_DIR; shift
SRC=${GCC_SRC_TREE:-$S/gcc-deadbugs}
SUFFIX=${GCC_BUILD_SUFFIX:-deadbugs}
W=${GCC_WORK_DIR:-/home/jlaw/test/deadbugs}
j=$(lscpu -p=core,socket | grep -v '^#' | sort -u | wc -l)
bb=$BUILD_ROOT/$t-binutils p=$bb/install
if [ ! -x "$p/bin/$t-as" ]; then
  mkdir -p "$bb" && cd "$bb"
  [ -f Makefile ] || "$S/binutils-gdb/configure" --target="$t" --prefix="$p" --disable-gdb --disable-gdbserver --disable-sim --disable-nls --disable-werror > configure.log 2>&1
  make -j"$j" -l"$j" all-binutils all-gas all-ld > make.log 2>&1
  make install-binutils install-gas install-ld > install.log 2>&1
fi
gb=$BUILD_ROOT/$t-bu-$SUFFIX
mkdir -p "$gb" "$W" && cd "$gb"
[ -f Makefile ] || "$SRC/configure" --target="$t" --enable-languages=c,c++,fortran --with-newlib --without-headers --disable-nls --disable-bootstrap --without-isl --with-as="$p/bin/$t-as" --with-ld="$p/bin/$t-ld" "$@" CFLAGS=-O2 CXXFLAGS=-O2 > configure.log 2>&1
make -j"$j" -l"$j" all-gcc > make.log 2>&1
echo "$(date '+%F %T') BUILD-BU $t exit 0" >> "$W/cross-builds.log"
