#!/usr/bin/env python3
"""Thin wrapper over gcc-common/imap-append.py for gcc-p3-prioritize."""
import importlib.util
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_COMMON = os.path.join(os.path.dirname(_ROOT), "gcc-common", "imap-append.py")
_spec = importlib.util.spec_from_file_location("gcc_common_imap_append", _COMMON)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

argv = list(sys.argv[1:])
if "--config" not in argv:
    argv = ["--config", os.path.join(_ROOT, "config.json")] + argv
if "--from-name" not in argv:
    argv = ["--from-name", "gcc-p3-prioritize"] + argv
if "--state-dir" not in argv:
    argv = ["--state-dir", os.path.expanduser("~/.local/share/gcc-p3-prioritize")] + argv
sys.exit(_mod.main(argv))
