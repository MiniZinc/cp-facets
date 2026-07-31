#!/usr/bin/env python3
"""Is the objective variable actually printed in the solution output?

The band stage reads the incumbent by regexing `objective = N` out of huub's
output. That only works if the model's output section happens to contain a
variable named `objective`.
"""
import json
import os
import collections
import glob

FZN = os.path.expanduser("~/Projects/cp-facets/fzn")
tags = ["atsp__instance1_0p05", "EchoSched__12-12-0-1_7",
        "collaborative-construction__37", "bacp__bacp-4"]
for tag in tags:
    p = f"{FZN}/{tag}.fzn.json"
    if not os.path.exists(p):
        continue
    d = json.load(open(p))
    obj = d.get("solve", {}).get("objective")
    out = d.get("output", [])
    print(f"{tag:34} method={d['solve'].get('method'):9} "
          f"obj={str(obj):20} in_output={obj in out}  output={out[:4]}")

print("\n=== across the whole flatten cache ===")
c = collections.Counter()
for p in glob.glob(f"{FZN}/*.fzn.json"):
    if "__" in os.path.basename(p) and p.count("__") > 1:
        continue
    try:
        d = json.load(open(p))
    except Exception:
        continue
    m = d.get("solve", {}).get("method", "satisfy")
    if m == "satisfy":
        continue
    obj = d.get("solve", {}).get("objective")
    c["objective-in-output" if obj in d.get("output", []) else "OBJECTIVE HIDDEN"] += 1
for k, v in c.most_common():
    print(f"  {k:24} {v}")
