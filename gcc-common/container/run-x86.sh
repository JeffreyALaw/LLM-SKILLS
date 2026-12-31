#!/bin/bash
# run-x86.sh <file.c|file.cc> <flags...>: host gcc -E -> trunk cc1/cc1plus -> host gcc -no-pie link, run.
# Prints "<flags>: exit=<rc> out=<stdout>".
f=$1; shift
SUFFIX=${GCC_BUILD_SUFFIX:-deadbugs}
B=${GCC_BUILD_DIR:-/home/jlaw/build/x86_64-linux-gnu-$SUFFIX/gcc}
d=$(mktemp -d)
case $f in *.cc|*.C|*.cpp) cc=g++; c1=$B/cc1plus;; *) cc=gcc; c1=$B/cc1;; esac
$cc -E "$f" -o "$d/t.i" 2>"$d/err" || { echo "$*: CPP FAIL"; rm -rf "$d"; exit 2; }
"$c1" -quiet "$@" "$d/t.i" -o "$d/t.s" 2>"$d/err" || { echo "$*: CC1 FAIL $(head -c 300 "$d/err")"; rm -rf "$d"; exit 2; }
$cc -no-pie "$d/t.s" -o "$d/a.out" 2>"$d/err" || { echo "$*: LINK FAIL $(head -c 300 "$d/err")"; rm -rf "$d"; exit 2; }
out=$(timeout 20 "$d/a.out" 2>&1); rc=$?
echo "$*: exit=$rc out=$(echo "$out" | head -c 100)"
rm -rf "$d"
