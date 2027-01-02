#!/bin/bash
# Archive the compilers of a finished build (shared compiler archive).
# Usage: archive-compilers.sh <gcc-src-worktree> <build-dir> <target>
# Stores stripped, zstd-compressed cc1/cc1plus/f951 under
#   $ARCHIVE/<host>/<target>/<rNN-NNNN-g<hash>>/
# Never fails the caller: archiving is best-effort (no-op if $ARCHIVE is read-only).
SRC_DIR=${GCC_SRC_DIR:-/home/jlaw/src}
src=$1 bdir=$2 target=$3
ARCHIVE=${ARCHIVE:-/home/jlaw/gcc-archive}
[ -w "$ARCHIVE" ] || exit 0
if command -v zstd >/dev/null; then z="zstd -q -3 -T0" x=zst; else z="xz -T0 -1" x=xz; fi
hash=$(git -C "$src" rev-parse HEAD) || exit 0
name=$(cd "$src" && "$SRC_DIR/gcc/contrib/git-descr.sh" HEAD 2>/dev/null)
[ -n "$name" ] || name=g$(git -C "$src" rev-parse --short=14 HEAD)
host=$(sed -n 's/^host=//p' "$bdir/gcc/config.status" 2>/dev/null | head -1)
[ -n "$host" ] || host=$(sed -n "s/^host_alias='\(.*\)'/\1/p;s/^build='\(.*\)'/\1/p" "$bdir/config.log" | head -1)
[ -n "$host" ] || host=$("$src/config.guess")
dir=$ARCHIVE/$host/$target/$name
if [ -f "$dir/META" ]; then
  if [ ! -f "$dir/f951.zst" ] && [ ! -f "$dir/f951.xz" ] && [ -x "$bdir/gcc/f951" ]; then
    strip -o "$dir/f951.tmp" "$bdir/gcc/f951" && $z -c "$dir/f951.tmp" > "$dir/f951.part" &&
      mv "$dir/f951.part" "$dir/f951.$x"
    rm -f "$dir/f951.tmp" "$dir/f951.part"
  fi
  exit 0
fi
mkdir -p "$dir.tmp" || exit 0
n=0
for p in cc1 cc1plus f951; do
  [ -x "$bdir/gcc/$p" ] || continue
  strip -o "$dir.tmp/$p" "$bdir/gcc/$p" && $z -c "$dir.tmp/$p" > "$dir.tmp/$p.$x" && rm "$dir.tmp/$p" && n=$((n+1))
done
[ $n -gt 0 ] || { rm -rf "$dir.tmp"; exit 0; }
[ -d "$bdir/gcc/include" ] && tar -chf - -C "$bdir/gcc" include | $z -c > "$dir.tmp/include.tar.$x"
{
  echo "name: $name"
  echo "hash: $hash"
  echo "host: $host"
  echo "target: $target"
  echo "date: $(date -u +%Y-%m-%dT%H:%M:%SZ)"
  echo "commit-date: $(git -C "$src" log -1 --format=%cI HEAD)"
  echo "configure: $(sed -n 's/^  \$ //p' "$bdir/config.log" | head -1)"
} > "$dir.tmp/META"
printf 'uses: 0\nlast-used: never\n' > "$dir.tmp/USAGE"
rm -rf "$dir" && mv "$dir.tmp" "$dir"
exit 0
