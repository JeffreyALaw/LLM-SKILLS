#!/bin/bash
# asm-fn.sh <rev-prefix|trunk> <target> <cc1|cc1plus|f951> <file> <func> <flags...>
# Print the assembly of <func> (mangled or plain label) compiled by the archived
# compiler whose entry starts with <rev-prefix> (or the trunk cross).
# <func> = ALL prints every function. Run inside the container.
set -u
SUFFIX=${GCC_BUILD_SUFFIX:-deadbugs}
W=${GCC_WORK_DIR:-/home/jlaw/test/deadbugs}
rev=$1 tgt=$2 cc=$3 f=$4 fn=$5; shift 5
if [ "$rev" = trunk ]; then d=/home/jlaw/build/$tgt-$SUFFIX/gcc
else
  e=$(ls -d /home/jlaw/gcc-archive/*/$tgt/$rev* 2>/dev/null | head -1)
  [ -n "$e" ] || { echo "no archive entry $rev for $tgt" >&2; exit 2; }
  d=/tmp/asmfn/$(basename "$e")
  [ -x "$d/$cc" ] || "$W/use-archived.sh" "$e" "$d" >/dev/null || exit 2
fi
inc=; [ -d "$d/include" ] && inc="-isystem $d/include"
"$d/$cc" -quiet $inc "$@" "$f" -o - 2>/dev/null |
  awk -v fn="$fn" 'fn=="ALL" && /^[^.\t][^ ]*:/ && !/^\.L/ {print; p=1; next} fn=="ALL" && /^\t\.(cfi_endproc|size)/ {p=0; next} $0 ~ "^\"?"fn"\"?:" {p=1; next} fn!="ALL" && p && /^\t\.(cfi_endproc|size)/ {exit} p && !/^\t\.(cfi|p2align|align|section|text|globl|type|weak|ident)/ && !/^\.LF[BE]/ {print}'
