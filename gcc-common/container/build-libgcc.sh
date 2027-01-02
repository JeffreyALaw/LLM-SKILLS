#!/bin/bash -l
# build-libgcc.sh <target>: build the target libgcc (shared and static) in the
# binutils-backed trunk cross /home/jlaw/build/<t>-bu-<suffix> (build-bu.sh
# first) and list what each libgcc_s.so exports.
SRC_DIR=${GCC_SRC_DIR:-/home/jlaw/src}
BUILD_ROOT=${GCC_BUILD_ROOT:-/home/jlaw/build}
set -u
t=$1
SRC=${GCC_SRC_TREE:-$SRC_DIR/gcc-deadbugs}
SUFFIX=${GCC_BUILD_SUFFIX:-deadbugs}
gb=$BUILD_ROOT/$t-bu-$SUFFIX
p=$BUILD_ROOT/$t-binutils/install/bin
[ -f "$gb/Makefile" ] && [ -x "$p/$t-as" ] || { echo "no bu cross for $t"; exit 3; }
export PATH=$PATH:$p
j=$(lscpu -p=core,socket | grep -v '^#' | sort -u | wc -l)
cd "$gb" || exit 3
git -C "$SRC" log -1 --format='source: %h %ci'
make -j"$j" -l"$j" all-gcc > make.log 2>&1 || { echo "all-gcc failed"; tail -n 5 make.log; exit 1; }
make configure-target-libgcc > make-libgcc.log 2>&1 || { echo "configure failed"; tail -n 5 make-libgcc.log; exit 1; }
rm -f "$t/libgcc/gthr-default.h"
make -j"$j" -l"$j" -C "$t/libgcc" thread_header=gthr-single.h SHLIB_LC=-nostartfiles NM="$p/$t-nm" >> make-libgcc.log 2>&1 || { echo "libgcc failed"; grep -E 'error:|\*\*\*|undefined' make-libgcc.log | cut -c1-200 | head -n 10; exit 1; }
gcc/xgcc -v 2>&1 | tail -n 1
grep -H '^enable_shared' "$t/libgcc/Makefile"
[ -n "$(find "$t" -name libgcc_s.so.1 -type f)" ] || { echo "NO SHARED LIBGCC BUILT"; exit 1; }
for so in $(find "$t" -name 'libgcc_s.so.1' -type f | sort); do
  echo "== $so"
  readelf --dyn-syms -W "$so" | awk '$5=="GLOBAL" && $7!="UND" && $8!="" {print $8}' | sort -u
done
echo DONE
