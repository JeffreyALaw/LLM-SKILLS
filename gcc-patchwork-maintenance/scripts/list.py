#!/usr/bin/env python3
"""List RISC-V patches (subject filter from config) as TSV: id state date name."""
import argparse, os, sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from pw import load_config, riscv_patches, series_name

ap = argparse.ArgumentParser()
ap.add_argument("--config")
ap.add_argument("--state", action="append", help="Patchwork state slug; repeatable; default action_states")
ap.add_argument("--all", action="store_true", help="include archived patches")
a = ap.parse_args()
cfg = load_config(a.config)
extra = {} if a.all else {"archived": "false"}
extra["state"] = a.state or cfg["action_states"]
ps = riscv_patches(cfg, extra)
for p in ps:
    print(p["id"], p["state"], p["date"][:10], p["name"], series_name(p), sep="\t")
print(f"{len(ps)} patches", file=sys.stderr)
