#!/usr/bin/env python3
"""Trustworthy headline numbers. Every figure prints as `count / base`, so no
percentage is ever quoted without the population it came from.

Populations (see census.py for the full reconciliation):
  178 problems eligible; 177 yield >=1 selectable instance -> 529
  problem-instances (network_50_cstr excluded: all its data files exceed the
  5MB cap). A stage's base is the number of records of that sub-stage, stated
  inline. All counts are derived, never hardcoded.
"""
import json
import math
import statistics
import collections

import benchmark_errata
import config

R = str(config.RESULTS_DIR)


def load(name, stage=None):
    recs = [benchmark_errata.correct(json.loads(l))
            for l in open(f"{R}/{name}.jsonl")]
    return [r for r in recs if stage is None or r.get("stage") == stage]


def frac(n, d):
    return f"{n}/{d} ({100 * n / d:.0f}%)" if d else f"{n}/0"


def bands(times, cuts=((0.1, "<100ms"), (1.0, "<1s"), (10.0, "<10s"))):
    n = len(times)
    return "  ".join(f"{lbl} {frac(sum(1 for t in times if t < c), n)}"
                     for c, lbl in cuts)


def pct(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    if len(xs) == 1:
        return xs[0]
    return statistics.quantiles(xs, n=100)[min(p, 99) - 1]


print("#" * 70)
print("# FACET EVALUATION - trustworthy summary")
print("# denominators shown as count/base throughout")
print("#" * 70)

# ---------------------------------------------------------------- RQ1
cov = load("coverage")
N = len(cov)
n_problems = len({r["problem"] for r in cov})
print(f"\nRQ1  COVERAGE   (base = {N} problem-instances, {n_problems} problems)")
c = collections.Counter(r["status"] for r in cov)
for k, v in c.most_common():
    print(f"     {k:18} {frac(v, N)}")
byp = collections.defaultdict(list)
for r in cov:
    byp[r["problem"]].append(r["status"])
full = sum(1 for s in byp.values() if all(x == "ok" for x in s))
part = sum(1 for s in byp.values()
           if any(x == "ok" for x in s) and not all(x == "ok" for x in s))
none = sum(1 for s in byp.values() if not any(x == "ok" for x in s))
P = len(byp)
print(f"     by problem (base = {P}): fully navigable {frac(full, P)}, "
      f"partly {frac(part, P)}, none {frac(none, P)}")

# ---------------------------------------------------------------- RQ2
print("\nRQ2  CLASSIFICATION LATENCY vs |L|   (scaling sub-stage)")
scok = load("scaling", "scaling")
byk = collections.defaultdict(list)
for r in scok:
    if r["status"] == "ok" and "facetTime" in r:
        byk[r["k"]].append(r["facetTime"])
print(f"     {'k':>4} {'base':>5} {'median':>9} {'p90':>9}   interactive")
for k in sorted(byk):
    ts = byk[k]
    print(f"     {k:>4} {len(ts):>5} {statistics.median(ts):>8.3f}s "
          f"{pct(ts, 90):>8.3f}s   <1s {frac(sum(1 for t in ts if t < 1), len(ts))}")

# ---------------------------------------------------------------- RQ3
print("\nRQ3  NAVIGATION-STEP LATENCY   (the interactivity claim)")
nav = [r for r in load("scaling", "nav") if r["status"] == "ok"]
steps = [s["time"] for r in nav for s in r.get("steps", [])]
S = len(steps)
print(f"     base = {S} steps across {len(nav)} instances")
print(f"     median {statistics.median(steps) * 1000:.0f}ms   "
      f"p90 {pct(steps, 90) * 1000:.0f}ms   p99 {pct(steps, 99) * 1000:.0f}ms")
print(f"     {bands(steps)}")

# ---------------------------------------------------------------- RQ4
print("\nRQ4  INTEGER CHAINS")
chok = load("chain", "chain")
ok = [r for r in chok if r["status"] == "ok"]
print(f"     resolved {frac(len(ok), len(chok))} of attempted chains")
capped = [r for r in ok if r.get("capped")]
uncapped = [r for r in ok if not r.get("capped")]
print(f"     domain capped at 512 rungs: {frac(len(capped), len(ok))}")
# oracle: vmin/vmax vs proved optimum, uncapped only
opt = {(r["problem"], r["instance"]): r for r in load("band", "optimise")
       if r.get("proved_optimal") and r.get("incumbent") is not None}
paired = [(r, opt[(r["problem"], r["instance"])]) for r in uncapped
          if (r["problem"], r["instance"]) in opt and "vmin" in r]
match = sum(1 for r, o in paired
            if (r["vmin"] if o["kind"] == "min" else r.get("vmax")) == o["incumbent"])
print(f"     ORACLE vmin/vmax == proved optimum (uncapped, paired): "
      f"{frac(match, len(paired))}")
pr = [(r["rungs"], r["facetChainProbes"]) for r in uncapped
      if r.get("rungs") and "facetChainProbes" in r]
if pr:
    ratio = statistics.median(p / (2 * math.log2(ru)) for ru, p in pr if ru > 1)
    print(f"     probes / (2*log2 rungs): median {ratio:.2f}  "
          f"(base {len(pr)} uncapped chains)")

# ---------------------------------------------------------------- RQ7
print("\nRQ7  NEAR-OPTIMAL BAND")
o = load("band", "optimise")
oo = [r for r in o if r["status"] == "ok"]
proved = sum(1 for r in oo if r.get("proved_optimal"))
print(f"     incumbents found {frac(len(oo), len(o))}   "
      f"proved optimal {frac(proved, len(oo))}   "
      f"budget-bound {frac(len(oo) - proved, len(oo))} (the E7 regime)")
bok = [r for r in load("band", "band") if r["status"] == "ok" and "facetTime" in r]
bt = [r["facetTime"] for r in bok]
print(f"     band classification latency (base {len(bt)}): "
      f"median {statistics.median(bt) * 1000:.0f}ms")
print(f"       {bands(bt)}")
# bimodal split by per-problem median
byp2 = collections.defaultdict(list)
for r in bok:
    byp2[r["problem"]].append(r["facetTime"])
fast = {p for p, ts in byp2.items() if statistics.median(ts) < 1.0}
ft = [t for p in fast for t in byp2[p]]
st = [t for p in byp2 if p not in fast for t in byp2[p]]
print(f"     bimodal: {frac(len(fast), len(byp2))} problems sub-1s median")
print(f"       fast-model runs (base {len(ft)}): {bands(ft)}")
print(f"       slow-model runs (base {len(st)}): "
      f"at 60s cap {frac(sum(1 for t in st if t >= 59), len(st))}")
# freedom curve monotonicity
by = collections.defaultdict(dict)
for r in bok:
    by[(r["problem"], r["instance"])][r["tolerance"]] = r.get("n_facets")
curves = {k: v for k, v in by.items() if len(v) >= 4}
mono = sum(1 for v in curves.values()
           if all((v.get(a) or 0) <= (v.get(b) or 0)
                  for a, b in zip(sorted(v), sorted(v)[1:])))
print(f"     freedom curves monotone in tolerance: "
      f"{frac(mono, len(curves))} (base = curves with >=4 tolerances)")
