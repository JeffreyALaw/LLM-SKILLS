"""Shared JSON config and secret loader for GCC skills.

Settings come from a skill's config.json (--config FILE overrides it).
Paths starting with ~ are expanded.
"""
import json
import os
import sys

DEFAULTS = {
    "bugzilla_url": "https://gcc.gnu.org/bugzilla",
    "api_key_file": "~/.config/gcc-bugzilla-apikey",
    "imap_port": 993,
}
MAIL_KEYS = ("imap_host", "user", "password_file")


def load(path, required=(), need_mail=False, extra_defaults=None):
    defaults = {**DEFAULTS, **(extra_defaults or {})}
    try:
        with open(path) as f:
            c = {**defaults, **json.load(f)}
    except FileNotFoundError:
        sys.exit(f"{path}: missing; create config.json for this skill")
    need = tuple(required) + (MAIL_KEYS if need_mail else ())
    missing = [k for k in need if not c.get(k)]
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
