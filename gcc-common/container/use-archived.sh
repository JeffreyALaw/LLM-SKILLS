#!/bin/bash
# Unpack an archived compiler for use, and record the use (when archive is writable).
# Usage: use-archived.sh <archive-entry-dir> <outdir>
set -eo pipefail
entry=$1 out=$2
[ -f "$entry/META" ] || { echo "no archive entry: $entry" >&2; exit 1; }
mkdir -p "$out"
# New entries are .zst, older ones .xz.
unz () { case $1 in *.zst) zstd -qdc "$1" ;; *) xz -dc "$1" ;; esac; }
for f in "$entry"/*.zst "$entry"/*.xz; do
  [ -f "$f" ] || continue
  n=$(basename "$f"); n=${n%.*}
  if [ "$n" = include.tar ]; then
    unz "$f" | tar -xf - -C "$out"
  else
    unz "$f" > "$out/$n"
    chmod +x "$out/$n"
  fi
done
if [ -w "$entry" ]; then
  (
    flock 9
    n=$(sed -n 's/^uses: //p' "$entry/USAGE" 2>/dev/null)
    printf 'uses: %d\nlast-used: %s\n' $(( ${n:-0} + 1 )) \
      "$(date -u +%Y-%m-%dT%H:%M:%SZ)" > "$entry/USAGE.tmp"
    mv "$entry/USAGE.tmp" "$entry/USAGE"
  ) 9> "$entry/.lock"
fi
echo "$out"
