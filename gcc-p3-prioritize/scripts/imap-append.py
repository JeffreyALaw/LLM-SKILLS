#!/usr/bin/env python3
"""Deliver gcc-p3-prioritize reports into an IMAP folder.

Usage: imap-append.py [--config FILE] <subject> <body-file>   queue one report, then flush
       imap-append.py [--config FILE] --flush                 deliver anything still queued
       imap-append.py [--config FILE] --check                 log in, make sure the folder exists

Settings (imap_host, imap_port, user, password_file, mail_folder, mail_to)
come from config.json in the skill directory.

Reliability:
  * Each report is first written to the outbox
    (~/.local/share/gcc-p3-prioritize/outbox/<time>-<n>.eml); nothing is
    lost if the network or the server is down.
  * Before APPEND, the folder is searched for the report's Message-ID, so
    a retry after a lost reply never duplicates it.
  * After APPEND, the Message-ID is searched for again; only then is the
    file moved to sent/.
  * Retries with backoff within a run; every run flushes the whole outbox
    oldest first.  Exit 75 (EX_TEMPFAIL) if anything is left queued.
Append only: never deletes or changes messages already in the folder.
"""
import argparse
import email
import imaplib
import os
import socket
import sys
import time
from email.message import EmailMessage
from email.utils import formatdate, make_msgid

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402

BASE = os.path.expanduser("~/.local/share/gcc-p3-prioritize")
OUT, SENT = os.path.join(BASE, "outbox"), os.path.join(BASE, "sent")


def queue(c, subject, body_file):
    with open(body_file, encoding="utf-8") as f:
        body = f.read()
    msg = EmailMessage()
    msg["From"] = "gcc-p3-prioritize <gcc-p3-prioritize@localhost>"
    msg["To"] = c.get("mail_to") or c["user"]
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain="gcc-p3-prioritize.localhost")
    msg.set_content(body)
    os.makedirs(OUT, exist_ok=True)
    name = f"{time.strftime('%Y%m%dT%H%M%S')}-{os.getpid()}.eml"
    tmp = os.path.join(OUT, "." + name)
    with open(tmp, "wb") as f:
        f.write(msg.as_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        f.flush()
        os.fsync(f.fileno())
    os.rename(tmp, os.path.join(OUT, name))


def quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def connect(c):
    m = imaplib.IMAP4_SSL(c["imap_host"], int(c["imap_port"]), timeout=60)
    # Gmail shows app passwords with spaces; they are not part of it.
    m.login(c["user"], config.secret(c["password_file"]).replace(" ", ""))
    folder = quote(c["mail_folder"])
    typ, _ = m.select(folder)
    if typ != "OK":
        m.create(folder)
        typ, _ = m.select(folder)
        if typ != "OK":
            raise RuntimeError(f"cannot select or create {c['mail_folder']}")
    return m


def present(m, msgid):
    m.noop()  # refresh the mailbox view before searching
    typ, data = m.search(None, "HEADER", "Message-ID", quote(msgid))
    return typ == "OK" and bool(data and data[0].split())


def flush(c):
    os.makedirs(OUT, exist_ok=True)
    os.makedirs(SENT, exist_ok=True)
    files = sorted(f for f in os.listdir(OUT) if f.endswith(".eml"))
    if not files:
        return 0
    m = None
    for attempt in range(4):
        try:
            m = m or connect(c)
            while files:
                path = os.path.join(OUT, files[0])
                with open(path, "rb") as f:
                    raw = f.read()
                msgid = email.message_from_bytes(raw)["Message-ID"]
                if not present(m, msgid):
                    typ, data = m.append(quote(c["mail_folder"]), None,
                                         imaplib.Time2Internaldate(time.time()), raw)
                    if typ != "OK":
                        raise RuntimeError(f"APPEND failed: {data}")
                    if not present(m, msgid):
                        raise RuntimeError(f"{msgid} not found after APPEND")
                os.rename(path, os.path.join(SENT, files[0]))
                print(f"delivered {files[0]}")
                files.pop(0)
            break
        except (OSError, socket.error, imaplib.IMAP4.error, RuntimeError) as e:
            print(f"attempt {attempt + 1}: {e}", file=sys.stderr)
            try:
                m and m.logout()
            except Exception:
                pass
            m = None
            if attempt < 3:
                time.sleep(15 * 2 ** attempt)
    if m:
        try:
            m.logout()
        except Exception:
            pass
    if files:
        print(f"{len(files)} report(s) still queued in {OUT}", file=sys.stderr)
        return 75
    return 0


def main():
    ap = argparse.ArgumentParser(description="Append reports to an IMAP folder.")
    ap.add_argument("--config", default=config.DEFAULT, help="default: %(default)s")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true")
    g.add_argument("--flush", action="store_true")
    ap.add_argument("subject", nargs="?")
    ap.add_argument("body_file", nargs="?")
    a = ap.parse_args()
    c = config.load(a.config, need_mail=True)
    if a.check:
        m = connect(c)
        print(f"ok: logged in, folder {c['mail_folder']} selectable")
        m.logout()
        return 0
    if a.flush:
        return flush(c)
    if not (a.subject and a.body_file):
        ap.error("need <subject> <body-file>, --flush or --check")
    queue(c, a.subject, a.body_file)
    return flush(c)


if __name__ == "__main__":
    sys.exit(main())
