"""Shared config loader for gcc-p3-prioritize scripts.

Settings come from config.json in the skill directory (--config FILE
overrides it).  Paths starting with ~ are expanded.
"""
import json
import os
import sys

DEFAULT = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                       "config.json")

DEFAULTS = {
    "bugzilla_url": "https://gcc.gnu.org/bugzilla",
    "api_key_file": "~/.config/gcc-bugzilla-apikey",
    "imap_port": 993,
    "mail_folder": "gcc-p3-prioritize",
}
MAIL_KEYS = ("imap_host", "user", "password_file")


def load(path=DEFAULT, need_mail=False):
    try:
        with open(path) as f:
            c = {**DEFAULTS, **json.load(f)}
    except FileNotFoundError:
        sys.exit(f"{path}: missing; copy config.json from the skill and fill it in")
    missing = [k for k in ("release",) + (MAIL_KEYS if need_mail else ()) if not c.get(k)]
    if missing:
        sys.exit(f"{path}: missing {', '.join(missing)}")
    for k in ("api_key_file", "password_file"):
        if c.get(k):
            c[k] = os.path.expanduser(c[k])
    c["bugzilla_url"] = c["bugzilla_url"].rstrip("/")
    return c


def secret(path):
    """Read a secret file; it must not be readable by group or others."""
    if os.stat(path).st_mode & 0o077:
        sys.exit(f"{path} must be mode 600")
    with open(path) as f:
        return f.read().strip()


def api_key(c):
    p = c.get("api_key_file")
    return secret(p) if p and os.path.exists(p) else None
