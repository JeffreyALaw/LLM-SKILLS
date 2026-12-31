#!/usr/bin/env python3
"""Deliver GCC skill reports into an IMAP folder (append-only, outbox-backed).

Usage:
  imap-append.py --config FILE [--from-name NAME] [--state-dir DIR] <subject> <body-file>
  imap-append.py --config FILE [--state-dir DIR] --flush
  imap-append.py --config FILE --check
  imap-append.py --legacy-conf FILE [--from-name NAME] [--state-dir DIR] ...

Reliability:
  * Each report is first written to <state-dir>/outbox/<time>-<pid>.eml.
  * Before APPEND, the folder is searched for Message-ID (no duplicates).
  * After APPEND, Message-ID is verified before moving the file to sent/.
  * Retries with backoff; flushes the whole outbox oldest first.
  * Exit 75 (EX_TEMPFAIL) if anything remains queued.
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

sys.path.insert(0, os.path.dirname(os.path.realpath(__file__)))
import config  # noqa: E402


def load_legacy_conf(path):
    path = os.path.expanduser(path)
    st = os.stat(path)
    if st.st_mode & 0o077:
        sys.exit(f"{path} must be mode 600")
    raw = {"port": "993", "folder": "dead-bugs"}
    with open(path) as f:
        for line in f:
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1)
                raw[k.strip()] = v.strip()
    for k in ("host", "user", "password"):
        if k not in raw:
            sys.exit(f"{path}: missing {k}=")
    return {
        "imap_host": raw["host"],
        "imap_port": int(raw["port"]),
        "user": raw["user"],
        "password_inline": raw["password"],
        "mail_folder": raw["folder"],
        "mail_to": raw.get("to") or raw["user"],
    }


def get_password(c):
    if "password_inline" in c:
        return c["password_inline"]
    # Gmail shows app passwords with spaces; they are not part of it.
    return config.secret(c["password_file"]).replace(" ", "")


def queue(c, subject, body_file, from_name, out_dir):
    with open(body_file, encoding="utf-8") as f:
        body = f.read()
    msg = EmailMessage()
    msg["From"] = f"{from_name} <{from_name}@localhost>"
    msg["To"] = c.get("mail_to") or c["user"]
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg["Message-ID"] = make_msgid(domain=f"{from_name}.localhost")
    msg.set_content(body)
    os.makedirs(out_dir, exist_ok=True)
    name = f"{time.strftime('%Y%m%dT%H%M%S')}-{os.getpid()}.eml"
    tmp = os.path.join(out_dir, "." + name)
    with open(tmp, "wb") as f:
        f.write(msg.as_bytes().replace(b"\r\n", b"\n").replace(b"\n", b"\r\n"))
        f.flush()
        os.fsync(f.fileno())
    os.rename(tmp, os.path.join(out_dir, name))


def quote(s):
    return '"' + s.replace("\\", "\\\\").replace('"', '\\"') + '"'


def connect(c):
    m = imaplib.IMAP4_SSL(c["imap_host"], int(c["imap_port"]), timeout=60)
    m.login(c["user"], get_password(c))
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


def flush(c, out_dir, sent_dir):
    os.makedirs(out_dir, exist_ok=True)
    os.makedirs(sent_dir, exist_ok=True)
    files = sorted(f for f in os.listdir(out_dir) if f.endswith(".eml"))
    if not files:
        return 0
    m = None
    for attempt in range(4):
        try:
            m = m or connect(c)
            while files:
                path = os.path.join(out_dir, files[0])
                with open(path, "rb") as f:
                    raw = f.read()
                # Unfold: a long Message-ID is folded onto a continuation line.
                msgid = "".join(email.message_from_bytes(raw)["Message-ID"].split())
                if not present(m, msgid):
                    typ, data = m.append(
                        quote(c["mail_folder"]),
                        None,
                        imaplib.Time2Internaldate(time.time()),
                        raw,
                    )
                    if typ != "OK":
                        raise RuntimeError(f"APPEND failed: {data}")
                    if not present(m, msgid):
                        raise RuntimeError(f"{msgid} not found after APPEND")
                os.rename(path, os.path.join(sent_dir, files[0]))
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
        print(f"{len(files)} report(s) still queued in {out_dir}", file=sys.stderr)
        return 75
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Append reports to an IMAP folder.")
    cfg_g = ap.add_mutually_exclusive_group(required=True)
    cfg_g.add_argument("--config", help="JSON config.json path")
    cfg_g.add_argument("--legacy-conf", help="KEY=VALUE config path (e.g. ~/.config/dead-bugs-imap)")
    ap.add_argument("--from-name", default="gcc-skill", help="Sender local name (default: %(default)s)")
    ap.add_argument("--state-dir", help="Outbox/sent base dir (default: ~/.local/share/<from-name>)")
    g = ap.add_mutually_exclusive_group()
    g.add_argument("--check", action="store_true")
    g.add_argument("--flush", action="store_true")
    ap.add_argument("subject", nargs="?")
    ap.add_argument("body_file", nargs="?")
    a = ap.parse_args(argv)

    if a.legacy_conf:
        c = load_legacy_conf(a.legacy_conf)
    else:
        c = config.load(a.config, need_mail=True, extra_defaults={"mail_folder": a.from_name})

    state_dir = os.path.expanduser(a.state_dir or f"~/.local/share/{a.from_name}")
    out_dir = os.path.join(state_dir, "outbox")
    sent_dir = os.path.join(state_dir, "sent")

    if a.check:
        m = connect(c)
        print(f"ok: logged in, folder {c['mail_folder']} selectable")
        m.logout()
        return 0
    if a.flush:
        return flush(c, out_dir, sent_dir)
    if not (a.subject and a.body_file):
        ap.error("need <subject> <body-file>, --flush or --check")
    queue(c, a.subject, a.body_file, a.from_name, out_dir)
    return flush(c, out_dir, sent_dir)


if __name__ == "__main__":
    sys.exit(main())
