#!/bin/bash
# Unattended daily run of the gcc-bug-scan skill (started by gcc-bug-scan.timer).
# Paths come from config.json. The report goes to <report_dir>/YYYY-MM-DD.md,
# errors to YYYY-MM-DD.err, and both are delivered to <mbox>.
SKILL=$(cd "$(dirname "$0")/.." && pwd) || exit 1
cfg() { python3 -I -c 'import json, os, sys
print(os.path.expanduser(json.load(open(sys.argv[1]))[sys.argv[2]]))' "$SKILL/config.json" "$1"; }
OUT=$(cfg report_dir) && REPO=$(cfg gcc_repo) && MBOX=$(cfg mbox) && LOGIN=$(cfg bugzilla_login) || exit 1
mkdir -p "$OUT"
D=$(date +%F)
cd "$HOME" || exit 1

PROMPT="/gcc-bug-scan This is an unattended scheduled run. In step 1 use the HTTPS fetch for unattended runs, not the ssh origin. Do every step, don't ask questions, and put any problems in the report."

"$HOME/.local/bin/claude" -p "$PROMPT" \
  --allowedTools \
    "Skill(gcc-bug-scan)" \
    "Bash(git -C $REPO fetch:*)" \
    "Bash(git -C ${REPO/#$HOME/\~} fetch:*)" \
    "Bash(python3 -I $SKILL/scripts/bugscan.py:*)" \
    "Bash(python3 -I ~/.claude/skills/gcc-bug-scan/scripts/bugscan.py:*)" \
  > "$OUT/$D.md" 2> "$OUT/$D.err"
rc=$?
echo "exit $rc at $(date)" >> "$OUT/$D.err"
# Deliver the report as a message in Thunderbird's Local Folders "GCC bugs" folder.
python3 -I "$SKILL/scripts/to-mbox.py" "$OUT/$D.md" "$OUT/$D.err" "$rc" "$MBOX" "$LOGIN" >> "$OUT/$D.err" 2>&1
exit $rc
