#!/bin/bash
# Quick health check on a long unattended facet sweep: how far it has got, and
# what the records look like so far. Reads RESULTS_DIR (see config.example.sh);
# the published run kept it on the benchmark machine under screen.
set -u
HERE="$(cd "$(dirname "$0")" && pwd)"
R="${RESULTS_DIR:-$HERE/results}"

echo "=== results dir ==="; echo "  $R"
if command -v screen >/dev/null 2>&1; then
  echo "=== screen ==="; screen -ls | grep -i facet || echo "  no facet session"
fi
echo "=== progress ==="; cat "$R/progress.txt" 2>/dev/null; tail -3 "$R/run.log" 2>/dev/null
echo "=== records ==="; wc -l "$R"/*.jsonl 2>/dev/null | grep -v total
echo "=== status breakdown ==="
RESULTS_DIR="$R" python3 - <<'PY'
import json, glob, collections, os
for f in sorted(glob.glob(os.path.join(os.environ["RESULTS_DIR"], "*.jsonl"))):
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
# Linux-only; the sweep was run pinned one job per physical core.
[ -r /proc/loadavg ] && { echo "=== load ==="; cat /proc/loadavg; }
exit 0
