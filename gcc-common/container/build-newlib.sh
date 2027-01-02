#!/bin/bash -l
# build-newlib.sh <target> [gcc configure args...]: full bare-metal toolchain
# (binutils, gcc c/c++, newlib + libgloss, libgcc; no libstdc++) so tests can
# be linked and run under qemu-user or a simulator.  Runs inside the container.
SRC_DIR=${GCC_SRC_DIR:-/home/jlaw/src}
BUILD_ROOT=${GCC_BUILD_ROOT:-/home/jlaw/build}
set -euE
t=$1 S=$SRC_DIR B=$BUILD_ROOT; shift
SRC=${GCC_SRC_TREE:-$S/gcc-deadbugs}
SUFFIX=${GCC_BUILD_SUFFIX:-deadbugs}
W=${GCC_WORK_DIR:-/home/jlaw/test/deadbugs}
p=$B/$t-tools
j=$(lscpu -p=core,socket | grep -v '^#' | sort -u | wc -l)
export PATH=$PATH:$p/bin          # after ccache and the host tools
log=; trap 'echo "FAILED, see $log"; tail -30 "$log"' ERR
step () { echo "$(date '+%F %T') $*"; }
if [ ! -x "$p/bin/$t-ld" ]; then
  step binutils; mkdir -p "$B/$t-binutils"; cd "$B/$t-binutils"; log=$PWD/build.log
  [ -f Makefile ] || "$S/binutils-gdb/configure" --target="$t" --prefix="$p" --disable-gdb --disable-gdbserver --disable-sim --disable-nls --disable-werror > "$log" 2>&1
  make -j"$j" -l"$j" MAKEINFO=true all-binutils all-gas all-ld >> "$log" 2>&1
  make MAKEINFO=true install-binutils install-gas install-ld >> "$log" 2>&1
fi
mkdir -p "$p/$t/include"; cp -r "$S/newlib-cygwin/newlib/libc/include/." "$p/$t/include/"
step gcc; mkdir -p "$B/$t-$SUFFIX" "$W"; cd "$B/$t-$SUFFIX"; log=$PWD/build.log
[ -f Makefile ] || "$SRC/configure" --target="$t" --prefix="$p" --enable-languages=c,c++ --with-newlib --with-headers=yes --disable-nls --disable-bootstrap --disable-shared --disable-threads --disable-libssp --without-isl "$@" CFLAGS=-O2 CXXFLAGS=-O2 > "$log" 2>&1
make -j"$j" -l"$j" MAKEINFO=true all-gcc >> "$log" 2>&1
make MAKEINFO=true install-gcc >> "$log" 2>&1
step newlib; mkdir -p "$B/$t-newlib"; cd "$B/$t-newlib"; log=$PWD/build.log
[ -f Makefile ] || "$S/newlib-cygwin/configure" --target="$t" --prefix="$p" --disable-nls > "$log" 2>&1
make -j"$j" -l"$j" MAKEINFO=true all >> "$log" 2>&1
make MAKEINFO=true install >> "$log" 2>&1
step libgcc; cd "$B/$t-$SUFFIX"; log=$PWD/build.log
make -j"$j" -l"$j" MAKEINFO=true all-target-libgcc >> "$log" 2>&1
make MAKEINFO=true install-target-libgcc >> "$log" 2>&1
step done; "$p/bin/$t-gcc" --version | head -1
echo "$(date '+%F %T') BUILD-NEWLIB $t exit 0" >> "$W/cross-builds.log"
