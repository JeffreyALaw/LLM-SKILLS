#!/bin/bash -l
# Shared bisection driver for dead-bugs (BISECT_MODE=fix, default) and
# bug-triage (BISECT_MODE=intro).
#
# Usage: auto-bisect.sh <pr> <target> <rev>...
#   <rev>... newest first.
#   - BISECT_MODE=fix   (default): first rev must be FIXED (check.sh exit 0);
#     probes older revs until MISSED (exit 1), bisects missed..fixed.
#   - BISECT_MODE=intro:           first rev must be BAD (check.sh exit 1);
#     probes older revs until GOOD (exit 0), bisects good..bad.
#   With a hint commit: <newest> <hint> <hint>^ <older revs...>; if <hint>
#   is new-state and <hint>^ is old-state, git bisect names <hint> right away.
#   Expects $GCC_WORK_DIR/<pr>/check.sh (arg: gcc dir; 0=good/fixed, 1=bad/missed).
#
# Also: auto-bisect.sh BUILD <target>
#       auto-bisect.sh RUN <pr> <script> [args]
SRC_DIR=${GCC_SRC_DIR:-/home/jlaw/src}
BUILD_ROOT=${GCC_BUILD_ROOT:-/home/jlaw/build}
mkdir -p "$BUILD_ROOT"
set -u
T=${GCC_WORK_DIR:-/home/jlaw/test/deadbugs}
SUFFIX=${GCC_BUILD_SUFFIX:-deadbugs}
SRC_TREE=${GCC_SRC_TREE:-$SRC_DIR/gcc-deadbugs}
SDIR=$(dirname "$0")
export BISECT_MODE=${BISECT_MODE:-fix}

if [ "$BISECT_MODE" = intro ]; then
  TERM_OLD=good TERM_NEW=bad
else
  TERM_OLD=missed TERM_NEW=fixed
fi

if [ "$1" = BUILD ]; then
  t=$2 b=$BUILD_ROOT/$2-$SUFFIX
  j=$(lscpu -p=core,socket | grep -v '^#' | sort -u | wc -l)
  native=; [ "$t" = "$(gcc -dumpmachine)" ] && native=--disable-multilib
  langs=c,c++,fortran; case $t in bpf*|mmix*) langs=c,c++;; esac
  mkdir -p "$b" && cd "$b" && { [ -f Makefile ] || "$SRC_TREE/configure" --target="$t" --enable-languages=$langs --with-newlib --without-headers --disable-nls --disable-bootstrap --without-isl $native CFLAGS=-O2 CXXFLAGS=-O2 > configure.log 2>&1; } && make -j$j -l$j all-gcc > make.log 2>&1
  r=$?; [ $r = 0 ] && "$SDIR/archive-compilers.sh" "$SRC_TREE" "$b" "$t"
  echo "$(date '+%F %T') BUILD $t exit $r" >> "$T/cross-builds.log"; exit $r
fi
if [ "$1" = RUN ]; then
  d=$T/$2; shift 2
  cd "$d" && { echo "$(date '+%F %T') start $*"; "$@"; r=$?; echo "$(date '+%F %T') exit $r"; } >> "$d/run.log" 2>&1
  exit 0
fi

pr=$1 target=$2; shift 2
P=$T/$pr
W=$SRC_DIR/gcc-bisect B=$BUILD_ROOT/bisect-$target
export BISECT_CHECKING=
if [ -s "$P/checking" ]; then
  BISECT_CHECKING=$(head -1 "$P/checking"); B=$BUILD_ROOT/bisect-checking-$target
  export CCACHE_READONLY=1
fi
export BISECT_CONF=
if [ -s "$P/configure" ]; then
  BISECT_CONF=$(head -1 "$P/configure"); B=$BUILD_ROOT/bisect-conf-$target
fi
STEP="$SDIR/bisect-step.sh $B $target $P/check.sh"
log () { echo "$(date '+%H:%M:%S') $*" >> "$P/progress.log"; }
cleanup () {
  if [ -s "$B.build-kinds" ]; then
    cp "$B.build-kinds" "$P/build-kinds.log"
    [ -n "$BISECT_CHECKING$BISECT_CONF" ] && log "checking=$BISECT_CHECKING conf=$BISECT_CONF: one-off builds, archive not used" ||
    log "archive: $(grep -c ' archived$' "$B.build-kinds")/$(wc -l < "$B.build-kinds") steps used archived compilers"
    [ -n "$BISECT_CHECKING$BISECT_CONF" ] ||
    echo "$(date '+%F %T') $pr $target archived=$(grep -c ' archived$' "$B.build-kinds") total=$(wc -l < "$B.build-kinds")" >> "$T/archive-hits.log"
  fi
  rm -f "$B.build-kinds"
  cd "$W" 2>/dev/null && git bisect reset -q HEAD >/dev/null 2>&1
  local q=$(awk '$1!="BUILD" && $1!="RUN" && NF>=3' "$T/queue" 2>/dev/null)
  if [ "${1:-}" != full ] && [ -n "$q" ]; then
    local keep= p
    if [ -z "$BISECT_CHECKING" ]; then
      for p in $(echo "$q" | awk -v t="$target" '$2==t{print $1}'); do
        [ -s "$T/$p/checking" ] || { keep=1; break; }
      done
    fi
    [ -n "$keep" ] || rm -rf "$B"
    log "cleanup done (worktree kept${keep:+, build dir kept for next $target job}); $(df -h "$BUILD_ROOT" | awk 'NR==2{print $4" free"}')"
    return
  fi
  cd "$SRC_DIR/gcc" && git worktree remove --force "$W" 2>/dev/null
  git worktree prune; rm -rf "$B" "$BUILD_ROOT"/bisect-*
  log "cleanup done; $(df -h "$BUILD_ROOT" | awk 'NR==2{print $4" free"}')"
}

free=$(df -BG --output=avail "$BUILD_ROOT" | tail -1 | tr -dc 0-9)
[ "$free" -lt 50 ] && { log "ABORT: only ${free}G free"; exit 1; }
cd "$SRC_DIR/gcc" && {
  git -C "$W" rev-parse --git-dir >/dev/null 2>&1 || {
    rm -rf "$W"
    git worktree prune
    git worktree add -q --detach "$W" "$1"
  }
} || { log "ABORT: worktree"; exit 1; }
cd "$W"
new_rev= old_rev= first=
for rev in "$@"; do
  git checkout -q --detach "$rev" || { log "probe $rev -> checkout failed"; first=${first:-skip}; continue; }
  $STEP; r=$?
  log "probe $rev ($(git rev-parse --short HEAD)) -> $r (0=$TERM_OLD 1=$TERM_NEW 125=skip)"
  first=${first:-$r}
  case $r in
    1) new_rev=$rev ;;
    0) old_rev=$rev; break ;;
  esac
done
if [ -z "$new_rev" ] && [ "$first" != 0 ]; then
  log "RESULT: SETUP PROBLEM - newest rev untestable (build failure or check can't tell); job set aside"
  [ -f "$B.build-failures" ] && { cat "$B.build-failures" >> "$P/progress.log"; rm -f "$B.build-failures"; }
  cleanup full; exit 3
fi
if [ -z "$new_rev" ]; then log "RESULT: newest rev not $TERM_NEW - nothing to bisect"; cleanup; exit 1; fi
if [ -z "$old_rev" ]; then log "RESULT: $TERM_NEW in every probed rev (oldest $TERM_NEW: $new_rev)"; cleanup; exit 0; fi
log "bisecting $old_rev ($TERM_OLD) .. $new_rev ($TERM_NEW)"
out=$(git bisect start --term-old="$TERM_OLD" --term-new="$TERM_NEW" "$new_rev" "$old_rev" 2>&1)
echo "$out" >> "$P/progress.log"
done_already=; echo "$out" | grep -q "is the first $TERM_NEW commit" && done_already=1

AH=$P/.archived-hashes
grep -h "^hash: " "${ARCHIVE:-/home/jlaw/gcc-archive}"/$(uname -m)-*/"$target"/*/META 2>/dev/null | cut -d' ' -f2 | sort -u > "$AH"
[ -n "$BISECT_CHECKING" ] && : > "$AH"
pick_archived () {
  local not=$(git for-each-ref --format='^%(objectname)' "refs/bisect/$TERM_OLD-*")
  local skip=$(git for-each-ref --format='%(objectname)' 'refs/bisect/skip-*')
  git rev-list --bisect-all "refs/bisect/$TERM_NEW" $not | awk -v hf="$AH" -v sk="$skip" '
    BEGIN { while ((getline h < hf) > 0) a[h] = 1; split(sk, s); for (i in s) x[s[i]] = 1 }
    !($1 in x) { n++; d = $2; gsub(/[^0-9]/, "", d); if (($1 in a) && d + 0 > best) { best = d + 0; bh = $1 } }
    END { if (bh != "" && best > 0) print bh }'
}
echo "$out" > "$P/bisect-run.log"
skips=0
held_125=
for i in $(seq 1 64); do
  [ -n "$done_already" ] && break
  a=$(pick_archived); tag=
  if [ -n "$a" ] && [ "$a" != "$(git rev-parse HEAD)" ]; then
    echo "steering to archived $a (git picked $(git rev-parse HEAD))" >> "$P/bisect-run.log"
    git checkout -q --detach "$a" || { echo "checkout $a failed" >> "$P/bisect-run.log"; break; }
    tag=" (archived pick)"
  fi
  $STEP; r=$?
  log "step $(git rev-parse --short HEAD) -> $r$tag"
  if [ "$r" -eq 125 ]; then
    skips=$((skips + 1))
    if [ "$skips" -ge 3 ]; then
      held_125=1
      break
    fi
  else
    skips=0
  fi
  case $r in 0) term=$TERM_OLD ;; 1) term=$TERM_NEW ;; *) term=skip ;; esac
  out=$(git bisect "$term" 2>&1); echo "$out" >> "$P/bisect-run.log"
  echo "$out" | grep -q "is the first $TERM_NEW commit" && break
  echo "$out" | grep -qE "only 'skip'ped commits|^error|^fatal" && break
done
rm -f "$AH"
git bisect log > "$P/bisect.log"
if [ -n "$held_125" ]; then
  log "RESULT: HELD - $skips consecutive 125 (skip) steps; stopping bisect"
  [ -f "$B.build-failures" ] && { log "build failures:"; cat "$B.build-failures" >> "$P/progress.log"; rm -f "$B.build-failures"; }
  log "ccache $(ccache -s | grep -m1 -E '^ *Hits')"
  cleanup
  log "DONE"
  exit 4
elif grep -q "is the first $TERM_NEW commit" "$P/bisect-run.log"; then
  h=$(grep -m1 "is the first $TERM_NEW commit" "$P/bisect-run.log" | cut -d' ' -f1)
  log "RESULT: first $TERM_NEW $("$SRC_DIR/gcc/contrib/git-descr.sh" "$h") $(git log -1 --format='%an | %cs | %s' "$h")"
else
  log "RESULT: bisect did not converge (see bisect-run.log)"
  tail -5 "$P/bisect-run.log" >> "$P/progress.log"
fi
[ -f "$B.build-failures" ] && { log "build failures:"; cat "$B.build-failures" >> "$P/progress.log"; rm -f "$B.build-failures"; }
log "ccache $(ccache -s | grep -m1 -E '^ *Hits')"
cleanup
log "DONE"
