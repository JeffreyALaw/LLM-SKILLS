#!/usr/bin/env python3
"""Append a gcc-bug-scan report to an mbox file as one email message.

Usage: to-mbox.py <report.md> <errors.err> <exit-code> <mbox> <to-address>
"""
import html, mailbox, os, re, sys
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

report_path, err_path, rc = sys.argv[1], sys.argv[2], int(sys.argv[3])
box_path, to_addr = sys.argv[4], sys.argv[5]

report = open(report_path).read().strip() if os.path.exists(report_path) else ""
errors = open(err_path).read().strip() if os.path.exists(err_path) else ""
day = os.path.basename(report_path).removesuffix(".md")
nbugs = len(set(re.findall(r"\[PR (\d+)\]", report)))

failed = rc != 0 or not report
subject = f"GCC bug scan {day}: " + ("FAILED" if failed else f"{nbugs} bug{'s' if nbugs != 1 else ''}")
text = report or "(no report produced)"
if failed and errors:
    text += "\n\n--- errors ---\n" + errors

# Plain text: turn [PR n](url) into "PR n <url>" so it's readable everywhere.
plain = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r"\1 <\2>", text)

# Minimal markdown -> HTML: links, **bold**, list items, paragraphs.
def to_html(md):
    out, in_list = [], False
    for line in md.splitlines():
        esc = html.escape(line)
        esc = re.sub(r"\[([^\]]+)\]\((https?://[^)]+)\)", r'<a href="\2">\1</a>', esc)
        esc = re.sub(r"\*\*(.+?)\*\*", r"<b>\1</b>", esc)
        if line.lstrip().startswith(("- ", "* ")):
            if not in_list:
                out.append("<ul>"); in_list = True
            out.append("<li>" + re.sub(r"^\s*[-*] ", "", esc) + "</li>")
            continue
        if in_list:
            out.append("</ul>"); in_list = False
        out.append(f"<p>{esc}</p>" if line.strip() else "")
    if in_list:
        out.append("</ul>")
    return "<html><body>" + "\n".join(out) + "</body></html>"

msg = EmailMessage()
# Placeholders where Thunderbird records read/deleted state, so it survives rebuilds.
msg["X-Mozilla-Status"] = "0000"
msg["X-Mozilla-Status2"] = "00000000"
msg["From"] = "gcc-bug-scan <gcc-bug-scan@localhost>"
msg["To"] = to_addr
msg["Subject"] = subject
msg["Date"] = formatdate(localtime=True)
msg["Message-ID"] = make_msgid(domain="localhost")
msg.set_content(plain)
msg.add_alternative(to_html(text), subtype="html")

os.makedirs(os.path.dirname(box_path), exist_ok=True)
box = mailbox.mbox(box_path)
box.lock()
try:
    box.add(msg)
    box.flush()
finally:
    box.unlock()
    box.close()
# Thunderbird doesn't notice outside appends; drop its index so it gets rebuilt.
try:
    os.remove(box_path + ".msf")
except FileNotFoundError:
    pass
print(f"appended '{subject}' to {box_path}")
