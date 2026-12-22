#!/usr/bin/env python3
"""Print fetched digests in brief form for classification.

Usage: show.py <pr>...

Drops release-retarget boilerplate, shortens commit-bot comments to their
subject line, and caps c#0 at 1000 and later comments at 220 characters, keeping
the first 4 and last 8 of the rest.
"""
import os
import re
import sys

RUN = os.path.expanduser("~/.local/share/gcc-p3-prioritize/run")
NOISE = re.compile(r"GCC \d+\.\d+(\.\d+)? (is being|has been) released|"
                   r"^Created attachment \d+\s*$", re.M)


def brief(text):
    head, *parts = re.split(r"\n(?=--- c#\d+ )", text)
    out = [head]
    for p in parts:
        hdr, _, body = p.partition("\n")
        body = body.strip()
        if NOISE.search(body) and len(body) < 400:
            continue
        if "branch has been updated by" in body:
            m = re.search(r"commit r[\d-]+-g\w+.*?\n\n\s*(.+)", body, re.S)
            body = "[commit] " + (m.group(1).splitlines()[0] if m else body[:150])
        else:
            n = 1000 if hdr.startswith("--- c#0 ") else 220
            body = body if len(body) <= n else body[:n] + " [...]"
        out.append(f"{hdr}\n{body}")
    if len(out) > 13:
        out = out[:5] + [f"({len(out) - 13} comments omitted)"] + out[-8:]
    return "\n".join(out)


for pr in sys.argv[1:]:
    with open(os.path.join(RUN, f"{pr}.txt")) as f:
        print(brief(f.read()))
    print("=" * 40)
