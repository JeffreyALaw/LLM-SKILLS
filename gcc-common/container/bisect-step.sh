#!/bin/bash
# One `git bisect` step (shared between dead-bugs and bug-triage).
# Runs inside the container, from the gcc worktree, through ccache.
#
# Usage: bisect-step.sh <build-dir> <target> <check-script>
#   <check-script> is called with the path of the gcc/ build directory
#   (cc1, cc1plus, f951 are there) and MUST exit:
#     0     -> good / working / fixed
#     1     -> bad / broken / missed
#     other -> untestable (skip)
#
# BISECT_MODE:
#   fix   (default, dead-bugs):  old=missed (exit 0), new=fixed (exit 1)
#   intro (bug-triage):          old=good   (exit 0), new=bad   (exit 1)
set -u
bdir=$1 target=$2 check=$3
MODE=${BISECT_MODE:-fix}
src=$(git rev-parse --show-toplevel)
rev=$(git rev-parse --short=12 HEAD)
trap 'git -C "$src" checkout -q -- . 2>/dev/null' EXIT
failures="${bdir%/}.build-failures"
ARCHIVE=${ARCHIVE:-/home/jlaw/gcc-archive}

verdict () {
  if [ "$MODE" = intro ]; then
    case $1 in
      0) exit 0 ;;   # good -> old term
      1) exit 1 ;;   # bad  -> new term
      *) exit 125 ;;
    esac
  else
    case $1 in
      0) exit 1 ;;   # fixed  -> new term
      1) exit 0 ;;   # missed -> old term
      *) exit 125 ;;
    esac
  fi
}

chk=${BISECT_CHECKING:-}
conf=${BISECT_CONF:-}
hash=$(git rev-parse HEAD)
pick=; pf="$(dirname "$check")/pick"
if [ -s "$pf" ]; then
  for h in $(grep -o '^[0-9a-f]\{7,40\}' "$pf"); do
    git merge-base --is-ancestor "$h" HEAD && continue
    git diff "$h^" "$h" -- . ':(exclude)*ChangeLog*' | git apply ||
      { echo "$(date -u +%FT%TZ) $rev: pick $h does not apply" >> "$failures"; exit 125; }
    pick="$pick+${h:0:11}"
  done
fi
meta=; [ -n "$chk$conf$pick" ] || meta=$(grep -lx "hash: $hash" "$ARCHIVE/$(uname -m)-"*"/$target"/*/META 2>/dev/null | head -1)
if [ -n "$meta" ]; then
  entry=$(dirname "$meta")
  if { ! grep -q '/include' "$check" || ls "$entry"/include.tar.* >/dev/null 2>&1; } &&
     { ! grep -q 'f951' "$check" || ls "$entry"/f951.* >/dev/null 2>&1; }; then
    adir="${bdir%/}.archived"
    rm -rf "$adir"
    if "$(dirname "$0")/use-archived.sh" "$entry" "$adir" > /dev/null; then
      echo "$rev archived" >> "${bdir%/}.build-kinds"
      "$check" "$adir"
      r=$?
      rm -rf "$adir"
      verdict $r
    fi
    rm -rf "$adir"
  fi
fi

configure () {
  local native=
  [ "$target" = "$(gcc -dumpmachine)" ] && native=--disable-multilib
  local langs=c,c++,fortran; case $target in bpf*|mmix*) langs=c,c++;; esac
  "$src/configure" --target="$target" --enable-languages=$langs \
    --with-newlib --without-headers --disable-nls \
    --disable-bootstrap --without-isl $native ${chk:+--enable-checking=$chk} $conf CFLAGS=-O2 CXXFLAGS=-O2 > configure.log 2>&1
}
build () {
  local j=$(lscpu -p=core,socket | grep -v '^#' | sort -u | wc -l)
  ( ulimit -f 1048576; timeout --foreground 2700 make -j$j -l$j all-gcc > make.log 2>&1 )
}
fresh1 () {
  rm -rf "$bdir" && mkdir -p "$bdir" && cd "$bdir" && configure && build
}
fresh () {
  fresh1 && return 0
  [ -z "${CXX:-}" ] && [ "$(git -C "$src" log -1 --format=%ct HEAD)" -lt 1577836800 ] || return 1
  local std
  for std in gnu++14 gnu++98; do
    export CXX="g++ -std=$std"
    fresh1 && { built_std=$std; unset CXX; return 0; }
  done
  unset CXX; return 1
}
built_std=

built=
if [ -f "$bdir/Makefile" ]; then
  cd "$bdir" && build && built=incremental
fi
if [ -z "$built" ]; then
  if fresh; then
    built=fresh
  else
    {
      echo "$(date -u +%FT%TZ) $rev: build failed (incremental and fresh)"
      grep -m5 -iE "error|\*\*\*" "$bdir/make.log" "$bdir/configure.log" 2>/dev/null
    } >> "$failures"
    exit 125
  fi
fi
echo "$rev $built$pick${built_std:+ $built_std}" >> "${bdir%/}.build-kinds"

[ -n "$chk$conf$pick" ] || [ ! -w "$ARCHIVE" ] || "$(dirname "$0")/archive-compilers.sh" "$src" "$bdir" "$target"
"$check" "$bdir/gcc"
verdict $?
