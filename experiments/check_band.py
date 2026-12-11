#!/usr/bin/env python3
"""Diagnose the band stage: is a missing incumbent genuine, or recoverable?"""
import collections
import json

import benchmark_errata
import config

R = str(config.RESULTS_DIR)
cov = {(r["problem"], r["instance"]): r
       for r in map(json.loads, open(f"{R}/coverage.jsonl"))}
band = [benchmark_errata.correct(json.loads(l)) for l in open(f"{R}/band.jsonl")]

opt = [r for r in band if r["stage"] == "optimise"]
print(f"=== band stage-1 (optimise, 300s, -f): {len(opt)} records ===")
print(" ", collections.Counter(r["status"] for r in opt).most_common())

ns = [r for r in opt if r["status"] == "no-solution"]
print(f"\nOf the {len(ns)} with no incumbent, what did coverage say "
      f"(satisfy-relaxed, 30s)?")
for k, v in collections.Counter(
        cov.get((r["problem"], r["instance"]), {}).get("status", "?")
        for r in ns).most_common():
    print(f"    coverage={k:18} {v}")

rec = [r for r in ns
       if cov.get((r["problem"], r["instance"]), {}).get("status") == "ok"]
print(f"\n>>> RECOVERABLE: coverage found a solution, B&B did not: {len(rec)}")
for r in rec[:15]:
    c = cov[(r["problem"], r["instance"])]
    print(f"    {r['problem']:26} {r['instance']:16} "
          f"cov_solve={c.get('solve_s', 0):6.2f}s  opt_solve={r.get('solve_s', 0):.0f}s")

ok = [r for r in opt if r["status"] == "ok"]
proved = sum(1 for r in ok if r.get("proved_optimal"))
print(f"\nincumbents found: {len(ok)}   proved optimal: {proved}   "
      f"budget-bound: {len(ok) - proved}  <- the regime E7 targets")

# Do the bands actually produce the freedom curve?
bands = [r for r in band if r["stage"] == "band" and r["status"] == "ok"]
by = collections.defaultdict(dict)
for r in bands:
    by[(r["problem"], r["instance"])][r["tolerance"]] = r.get("n_facets")
mono = sum(1 for v in by.values()
           if len(v) >= 3 and all(v.get(a, 0) <= v.get(b, 0)
                                  for a, b in zip(sorted(v), sorted(v)[1:])))
print(f"\nband curves: {len(by)} instances; {mono} monotone non-decreasing in tolerance")
ex = [k for k, v in by.items() if len(set(v.values())) > 1][:5]
for k in ex:
    print(f"    {k[0]:22} {k[1]:14} " +
          "  ".join(f"{t:g}%:{n}" for t, n in sorted(by[k].items())))
