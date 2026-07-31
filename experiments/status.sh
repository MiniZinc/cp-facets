#!/bin/bash
# Quick health check on the unattended facet sweep.
R=~/Projects/cp-facets/results
echo "=== screen ==="; screen -ls | grep facets || echo "  NOT RUNNING"
echo "=== progress ==="; cat $R/progress.txt 2>/dev/null; tail -3 $R/run.log
echo "=== records ==="; wc -l $R/*.jsonl 2>/dev/null | grep -v total
echo "=== status breakdown ==="
python3 - <<'PY'
import json, glob, collections, os
for f in sorted(glob.glob(os.path.expanduser("~/Projects/cp-facets/results/*.jsonl"))):
    c = collections.Counter()
    for line in open(f):
        try:
            r = json.loads(line)
            c[(r.get("stage"), r.get("status"))] += 1
        except Exception:
            pass
    for (st, stat), n in sorted(c.items(), key=lambda x: -x[1]):
        print(f"  {st or '?':10} {stat or '?':24} {n}")
PY
echo "=== load ==="; cat /proc/loadavg
