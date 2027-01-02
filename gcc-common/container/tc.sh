#!/bin/bash
# tc.sh <file>... [options]: compile testcases at every -O level with trunk
# and/or archived compilers; equal results are merged into one line.  Runs
# inside the container.  Compile only (cc1, cc1plus, f951): no linking/running.
#   -t <target>,...   default x86_64; short names work (arm, aarch64, avr, ...)
#   -r <rev>,...      default trunk; r9-6422 = that archived compiler
#   -O "<levels>"     default "-O0 -O1 -O2 -O3 -Os"
#   -f "<set>|<set>"  flag sets, each tried in turn
#   -a "<flags>"      flags added to every set
#   -g <ERE>          also print matching assembly lines
#   -n <N>            lines shown per result (default 6)
#   -T <seconds>      limit per compile (default 30)
# Results: ok | ok + warnings | rc=N + errors | ICE ... | TIMEOUT | KILLED.
# Write <dir of file>/check.sh from the same flags (files of one language in one
# directory, one target), and run it on trunk.  At least one of:
#   -b <ERE>   the bug: a match in diagnostics or assembly = missed (exit 1)
#   -w <ERE>   wanted: must match at every level, else missed (exit 1)
# Neither a match nor a clean compile = can't tell (exit 2).  With -b/-w,
# -F replaces an existing check.sh.
# Crosses have no libc headers: declare what the testcase needs; for stdint.h
# add -ffreestanding.
# Env: GCC_WORK_DIR, GCC_BUILD_SUFFIX, GCC_ARCHIVE, TC_JOBS.
set -u
SDIR=$(cd "$(dirname "$0")" && pwd)
W=${GCC_WORK_DIR:-/home/jlaw/test/deadbugs}
SUFFIX=${GCC_BUILD_SUFFIX:-deadbugs}
BUILD=/home/jlaw/build
ARCH=${GCC_ARCHIVE:-/home/jlaw/gcc-archive}
MAXJ=${TC_JOBS:-10}
targets=x86_64 revs=trunk levels="-O0 -O1 -O2 -O3 -Os" sets= all= pat= n=6 T=30 bad= want= force=
files=()
die () { echo "tc.sh: $*" >&2; exit 2; }
while [ $# -gt 0 ]; do
  case $1 in
    -h|--help) sed -n '2,/^set -u/{/^#/p}' "$0"; exit 0 ;;
    -F) force=1; shift; continue ;;
    -[trOfagnTbw]) [ $# -ge 2 ] || die "$1 needs a value" ;;
    -*) die "unknown option $1 (compiler flags go in -a or -f)" ;;
    *) files+=("$1"); shift; continue ;;
  esac
  case $1 in
    -t) targets=$2 ;; -r) revs=$2 ;; -O) levels=$2 ;; -f) sets=$2 ;; -a) all=$2 ;;
    -g) pat=$2 ;; -n) n=$2 ;; -T) T=$2 ;; -b) bad=$2 ;; -w) want=$2 ;;
  esac
  shift 2
done
[ ${#files[@]} -gt 0 ] || die "no file (-h for help)"

target () {  # short name -> target with a build, or an archive for old revs
  local t=$1 c
  for c in "$t" "$t-linux-gnu" "$t-linux-gnueabi" "$t-elf"; do
    [ -d "$BUILD/$c-$SUFFIX/gcc" ] && { echo "$c"; return; }
  done
  for c in "$t" "$t-linux-gnu" "$t-linux-gnueabi" "$t-elf"; do
    ls -d "$ARCH"/*/"$c" >/dev/null 2>&1 && { echo "$c"; return; }
  done
  c=$(cd "$BUILD" && ls -d "$t"-*-"$SUFFIX" 2>/dev/null | grep -vE -- '-(bu|isl|glibc|objcxx)-[^-]*$' | sed "s/-$SUFFIX\$//")
  [ -n "$c" ] && [ "$(wc -l <<<"$c")" = 1 ] && { echo "$c"; return; }
  echo "tc.sh: target $t: ${c:+ambiguous: }${c:-no build or archive}" | tr '\n' ' ' >&2; echo >&2; return 1
}
compiler () {  # target rev -> compiler directory
  local t=$1 r=$2 e R
  if [ "$r" = trunk ]; then
    [ -d "$BUILD/$t-$SUFFIX/gcc" ] || { echo "tc.sh: no trunk build for $t" >&2; return 1; }
    echo "$BUILD/$t-$SUFFIX/gcc"; return
  fi
  e=$(ls -d "$ARCH"/*/"$t/$r"-g* "$ARCH"/*/"$t/$r" 2>/dev/null | head -1)
  if [ -z "$e" ]; then
    echo "tc.sh: $r not archived for $t; nearest: $( { ls "$ARCH"/*/"$t" 2>/dev/null | sed -n 's/^\(r[0-9]*-[0-9]*\)-g.*/\1/p'; echo "$r"; } | sort -Vu | grep -x -B2 -A2 -- "$r" | grep -vx -- "$r" | tr '\n' ' ')" >&2; return 1
  fi
  R=$W/.pfref/$t/$(basename "$e")
  if [ ! -d "$R" ]; then
    mkdir -p "$W/.pfref/$t"
    ( flock 9
      [ -d "$R" ] && exit 0
      "$SDIR/use-archived.sh" "$e" "$R.tc$$" >/dev/null 2>&1 && mv "$R.tc$$" "$R" || { rm -rf "$R.tc$$"; exit 1; }
    ) 9> "$W/.pfref/$t/.tc.lock" || { echo "tc.sh: cannot unpack $e" >&2; return 1; }
  fi
  echo "$R"
}
front () {
  case $1 in
    *.c|*.i) echo cc1 ;;
    *.C|*.cc|*.cpp|*.cxx|*.c++|*.ii|*.H) echo cc1plus ;;
    *.[fF]|*.[fF]90|*.[fF]95|*.[fF]03|*.[fF]08|*.[fF]18|*.for|*.FOR) echo f951 ;;
    *) return 1 ;;
  esac
}
# Header flags: shell text, $d is the compiler directory.
incs () {  # target front-end
  [ "$2" = f951 ] && return
  if [ "$1" = x86_64-linux-gnu ]; then
    echo '-nostdinc -isystem $d/include'"$([ "$2" = cc1plus ] && echo ' -isystem /usr/include/c++/14 -isystem /usr/include/x86_64-linux-gnu/c++/14') -isystem /usr/include/x86_64-linux-gnu -isystem /usr/include"
  else echo '-nostdinc -isystem $d/include'; fi
}

if [ -n "$bad$want" ]; then
  [[ $targets != *,* ]] || die "-b/-w: one target"
  fe= o= names=
  for f0 in "${files[@]}"; do
    f=$(readlink -f "$f0"); [ -f "$f" ] || die "no file $f0"
    x=$(front "$f") || die "unknown file type $f"
    [ "${fe:-$x}" = "$x" ] && [ "${o:-$(dirname "$f")/check.sh}" = "$(dirname "$f")/check.sh" ] ||
      die "-b/-w: files must have one language and one directory"
    fe=$x o=$(dirname "$f")/check.sh names="$names $(printf %q "$(basename "$f")")"
  done
  t=$(target "$targets") || exit 2
  [ ! -e "$o" ] || [ -n "$force" ] || die "$o exists (-F replaces it)"
  for e in "$bad" "$want"; do [ -z "$e" ] || { grep -qE -- "$e" </dev/null; [ $? -lt 2 ] || die "bad pattern $e"; }; done
  {
    echo '#!/bin/bash'
    echo "# by tc.sh: 0 fixed, 1 missed, 2 can't tell.  \$1 = compiler directory"
    echo "d=\$(readlink -f \"\$1\"); c=\$d/$fe; h=\$(dirname \"\$(readlink -f \"\$0\")\")"
    printf 'bad=%q want=%q\n' "$bad" "$want"
    echo '[ -x "$c" ] || exit 2'
    echo 'w=$(mktemp -d); trap '\''rm -rf "$w"'\'' EXIT; cd "$w" || exit 2; ulimit -c 0; ulimit -f 51200'
    printf 'sets=%q\n' "${sets:-}"
    echo 'IFS="|" read -ra S <<<"$sets|"'
    echo "for f in$names; do"' for s in "${S[@]}"; do for o in '"$levels"'; do'
    echo "  LC_ALL=C timeout -s 9 $T \"\$c\" -quiet $(incs "$t" "$fe") \$o $all \$s \"\$h/\$f\" -o s >e 2>&1; rc=\$?"
    echo '  [ -n "${V:-}" ] && { echo "$f $s $o rc=$rc"; head -n 4 e; }'
    echo '  touch s; [ -n "$bad" ] && grep -qE -- "$bad" e s && exit 1'
    echo '  if [ -n "$want" ] && grep -qE -- "$want" e s; then rm -f e s; continue; fi'
    echo '  [ $rc = 0 ] || exit 2'
    echo '  [ -z "$want" ] || exit 1; rm -f e s'
    echo 'done; done; done; exit 0'
  } > "$o" && chmod +x "$o"
  d=$(compiler "$t" trunk) || { echo "$o written, not run"; exit 0; }
  "$o" "$d"; rc=$?
  case $rc in 0) v=fixed ;; 1) v=MISSED ;; *) v="CAN'T TELL" ;; esac
  echo "$o written; trunk $t: $rc ($v)"
  exit 0
fi

D=$(mktemp -d); trap 'rm -rf "$D"' EXIT
one () {  # outdir compiler-dir front-end incs file flags...
  local w=$1 d=$2 fe=$3 inc=$4 f=$5 rc; shift 5
  mkdir -p "$w" && cd "$w" || return
  ulimit -c 0; ulimit -f 51200   # 50 MB: runaway diagnostics
  eval "inc=\"$inc\""
  LC_ALL=C timeout -s 9 "$T" "$d/$fe" -quiet $inc "$@" "$f" -o s >e 2>&1; rc=$?
  {
    if grep -qE 'internal compiler error|Segmentation fault' e; then
      echo "ICE: $(grep -m1 -E 'internal compiler error|Segmentation fault' e | sed 's/.*internal compiler error: //') $(grep -m1 -oE 'in [A-Za-z_0-9:~<>]+, at [^ ]+' e)"
    elif [ $rc = 137 ]; then echo "TIMEOUT ${T}s"
    elif [ $rc = 153 ]; then echo "KILLED: output over 50 MB"
    elif [ $rc = 0 ]; then echo ok
    else echo "rc=$rc"; fi
    grep -aE '(^|: )(fatal error|error|warning|sorry|Error|Warning|Fatal Error)(, unimplemented)?: ' e | grep -v 'internal compiler error' |
      sed "s#^$f:##; s#^/.*/##" | cut -c1-200 | awk -v n="$n" 'u[$0]++ {next} ++k<=n {print "  " $0} END {if (k>n) print "  ... " k-n " more"}'
    # no recognizable diagnostic: show the raw text
    [ $rc != 0 ] && [ $rc != 153 ] && ! grep -qaE 'rror|ICE|internal' e && head -n 3 e | cut -c1-200 | sed 's/^/  /'
    if [ -n "$pat" ] && [ $rc = 0 ] && [ -f s ]; then
      grep -aE -- "$pat" s | tr '\t' ' ' | cut -c1-160 | awk -v n="$n" 'NR<=n {print "  |" $0} END {if (!NR) print "  |no match"; if (NR>n) print "  |... " NR-n " more"}'
    fi
  } > r
  rm -f e s
}
IFS='|' read -ra S <<<"$sets|"
i=0; lab=(); st=0
for f0 in "${files[@]}"; do
  f=$(readlink -f "$f0"); [ -f "$f" ] || { echo "$f0: no such file"; st=2; continue; }
  fe=$(front "$f") || { echo "$f0: unknown file type"; st=2; continue; }
  for t0 in ${targets//,/ }; do
    t=$(target "$t0" 2>"$D/err") || { echo "$f0: $(cat "$D/err")"; st=2; continue; }
    for r in ${revs//,/ }; do
      d=$(compiler "$t" "$r" 2>"$D/err") || { echo "$f0: $(cat "$D/err")"; st=2; continue; }
      [ -x "$d/$fe" ] || { echo "$f0: no $fe for $t $r"; st=2; continue; }
      inc=$(incs "$t" "$fe")
      for s in "${S[@]}"; do for o in $levels; do
        while [ "$(jobs -rp | wc -l)" -ge "$MAXJ" ]; do wait -n; done
        ( one "$D/$i" "$d" "$fe" "$inc" "$f" $o $all $s ) 2>/dev/null &   # no "killed" notes
        lab[i]="$f0"$'\t'"$t $r${s:+ [$s]}"$'\t'"$o"; i=$((i+1))
      done; done
    done
  done
done
wait
# Merge: levels with one result, then targets/revs/flag sets with equal levels.
k=0
while [ $k -lt $i ]; do
  printf '%s\t' "${lab[k]}"; if [ -f "$D/$k/r" ]; then tr '\n' '\001' < "$D/$k/r"; else printf 'not run'; fi; echo; k=$((k+1))
done | awk -F'\t' '
  { c=$1 FS $2; if (!(c in seen)) {seen[c]=1; cs[++nc]=c; file[c]=$1; cfg[c]=$2}
    if (!((c,$4) in lv)) {res[c,++nr[c]]=$4; lv[c,$4]=$3} else lv[c,$4]=lv[c,$4] " " $3 }
  END {
    for (i=1;i<=nc;i++) { c=cs[i]; b=file[c] FS
      for (j=1;j<=nr[c];j++) b=b (nr[c]==1 && lv[c,res[c,j]] ~ / / ? "all levels" : lv[c,res[c,j]]) ": " res[c,j] "\001"
      if (!(b in who)) {ord[++nb]=b; who[b]=cfg[c]} else who[b]=who[b] "; " cfg[c] }
    for (i=1;i<=nb;i++) { b=ord[i]; split(b,p,FS); t=p[2]
      if (p[1]!=last) {print "== " p[1]; last=p[1]}
      gsub(/\001+/,"\n",t); sub(/\n$/,"",t); print who[b]; gsub(/\n/,"\n  ",t); print "  " t } }'
exit $st
