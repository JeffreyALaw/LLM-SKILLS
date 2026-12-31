#!/usr/bin/env python3
"""Thin wrapper over gcc-common/bz-link.py for gcc-p3-prioritize priority links."""
import argparse
import importlib.util
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_COMMON = os.path.join(os.path.dirname(_ROOT), "gcc-common", "bz-link.py")
_spec = importlib.util.spec_from_file_location("gcc_common_bz_link", _COMMON)
_mod = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_mod)

ap = argparse.ArgumentParser(description="Build a priority update link.")
ap.add_argument("--config", default=os.path.join(_ROOT, "config.json"), help="default: %(default)s")
ap.add_argument("pr", type=int)
ap.add_argument("priority", choices=["P1", "P2", "P4", "P5"])
a = ap.parse_args()
sys.exit(_mod.main(["--config", a.config, "--url-only", "--set", str(a.pr), f"priority={a.priority}"]))
