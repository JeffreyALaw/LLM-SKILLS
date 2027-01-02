#!/bin/bash
# run-qemu.sh <arm|aarch64> <file> <flags>...: run test under qemu-user, in the
# container. Compiles with the distro cross gcc (sanity column) and trunk
# cc1/cc1plus (own headers + cross glibc; no libstdc++); distro cross gcc
# assembles and links (-static). Each <flags> = one set.
BUILD_ROOT=${GCC_BUILD_ROOT:-/home/jlaw/build}
B=$BUILD_ROOT
SUFFIX=${GCC_BUILD_SUFFIX:-deadbugs}
t=$1 f=$2; shift 2
case $t in
  arm) x=arm-linux-gnueabihf q=qemu-arm T=$B/arm-linux-gnueabi-$SUFFIX/gcc
       base="-march=armv7-a+fp -mfloat-abi=hard";;
  aarch64) x=aarch64-linux-gnu q=qemu-aarch64 T=$B/aarch64-linux-gnu-$SUFFIX/gcc base=;;
  *) echo "unknown target $t"; exit 2;;
esac
case $f in *.cc|*.C|*.cpp) cc=$x-g++ c1=cc1plus;; *) cc=$x-gcc c1=cc1;; esac
d=$(mktemp -d); trap 'rm -rf "$d"' EXIT
run() { out=$( (timeout 20 "$q" "$d/a.out") 2>&1); rc=$?; echo "    $1: $out [exit $rc]"; }
echo "trunk cc1: $(stat -c %y "$T/$c1" | cut -c1-16)"
for o in "$@"; do
  echo "  $o"
  if $cc $base $o -static "$f" -o "$d/a.out" 2>"$d/err"; then run "distro $($cc -dumpfullversion)"
  else echo "    distro: BUILD FAIL $(head -1 "$d/err")"; fi
  if "$T/$c1" -quiet -nostdinc -isystem "$T/include" -isystem "$T/include-fixed" -isystem "/usr/$x/include" \
       $base $o "$f" -o "$d/t.s" 2>"$d/err" && $x-gcc $base -static "$d/t.s" -o "$d/a.out" 2>"$d/err"; then run trunk
  else echo "    trunk: BUILD FAIL $(grep -m1 -i error "$d/err")"; fi
done
