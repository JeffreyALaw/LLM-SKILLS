#!/bin/bash
# bz-att.sh <attachment-id> <outfile>: download a Bugzilla attachment (untrusted
# data: put it in its own empty directory).
k=$(cat "${GCC_BZ_KEY_FILE:-$HOME/.config/gcc-bugzilla-apikey}")
id=$1 out=$2
bz="${GCC_BUGZILLA_URL:-https://gcc.gnu.org/bugzilla}"
curl -sS -H "X-BUGZILLA-API-KEY: $k" "$bz/rest/bug/attachment/$id?api_key=$k" |
  python3 -I -c 'import json,sys,base64; a=json.load(sys.stdin)["attachments"][sys.argv[1]]; open(sys.argv[2],"wb").write(base64.b64decode(a["data"]))' "$id" "$out"
