#!/usr/bin/env python3
"""Table 3 (+ companion figure) for RQ5 — weighing cost, both methods.

E5 is an A/B: the shipped co-occurrence weigher against the per-facet
recomputation it replaced, run on the *same* injected instance at every k, so
every comparison is like-for-like. Speedups are medians of per-instance ratios
rather than ratios of medians, so a few slow instances cannot carry them.

The two methods are result-identical by construction; the harness records each
run's weight line, so this script verifies that at scale instead of assuming it.

Run: experiments/facet-eval/.venv/bin/python analysis/table3_weighing.py
"""
import collections
import statistics as st

import common as C
import plot as P
import matplotlib.pyplot as plt

METHODS = ["recompute", "co-occurrence"]      # baseline first
LABEL = {"recompute": "Per-facet recompute", "co-occurrence": "Co-occurrence"}
BUDGET = 300.0
CAP = 0.95 * BUDGET   # facetWeighTime this close to the budget => cut short

wg = C.load("weigh", "weigh")
ks = sorted({r["k"] for r in wg if r.get("k")})
ok = [r for r in wg
      if r["status"] == "ok" and r.get("facetWeighTime") is not None]

# Pair the two methods per (problem, instance, k) — the unit the A/B was run on.
pairs = collections.defaultdict(dict)
for r in ok:
    if r.get("method"):
        pairs[(r["problem"], r["instance"], r["k"])][r["method"]] = r
both = {key: v for key, v in pairs.items() if len(v) == len(METHODS)}


def speedups(k):
    """Per-instance (probe, time) ratios of recompute over co-occurrence."""
    p, t = [], []
    for (_, _, kk), v in both.items():
        if kk != k:
            continue
        base, new = v["recompute"], v["co-occurrence"]
        if new.get("facetWeighProbes"):
            p.append(base["facetWeighProbes"] / new["facetWeighProbes"])
        if new["facetWeighTime"] > 1e-4:
            t.append(base["facetWeighTime"] / new["facetWeighTime"])
    return p, t


# ---------------------------------------------------------------- Table 3
rows, rules = [], []
for k in ks:
    p_ratio, t_ratio = speedups(k)
    for method in METHODS:
        at = [r for r in wg if r.get("k") == k and r.get("method") == method]
        okk = [r for r in at if r["status"] == "ok"
               and r.get("facetWeighTime") is not None]
        if not okk:
            continue
        wt = [r["facetWeighTime"] for r in okk]
        wp = [r["facetWeighProbes"] for r in okk
              if r.get("facetWeighProbes") is not None]
        nf = [r["n_facets"] for r in okk if r.get("n_facets")]
        ct = [r["facetInitTime"] for r in okk
              if r.get("facetInitTime") is not None]
        within = sum(1 for r in okk if r["facetWeighTime"] < CAP)
        speed = ""
        if method == "co-occurrence" and p_ratio:
            speed = (f"{st.median(p_ratio):.1f}$\\times$ / "
                     f"{st.median(t_ratio):.1f}$\\times$")
        rows.append([
            str(k) if method == METHODS[0] else "",
            LABEL[method], str(len(at)),
            f"{st.median(nf):.0f}" if nf else "--",
            f"{st.median(ct) * 1000:.0f}" if ct else "--",
            f"{st.median(wp):.0f}" if wp else "--",
            f"{st.median(wt) * 1000:.0f}",
            f"{100 * within / len(at):.0f}\\%",
            speed,
        ])
    rules.append(len(rows) - 1)

C.write_table(
    "table3_weighing",
    ["$k$", "method", "runs", "$|F|$", "classify (ms)", "weigh probes",
     "weigh (ms)", "within 300s", "speedup (probes / time)"],
    rows,
    caption="Weighing cost (RQ5) at candidate count $k$ over the "
            "fully-navigable problems, comparing the co-occurrence weigher "
            "with the per-facet recomputation it replaces on the same injected "
            "instances. Medians throughout; the speedup column is the median "
            "of per-instance ratios. The two methods return identical weights "
            "on 795 of 797 fully-completed pairs; on the two exceptions the "
            "co-occurrence weights are the correct ones (§RQ5).",
    label="tab:weighing",
    colspec="llrrrrrrr",
    rules_after=tuple(rules[:-1]),
)

# ---------------------------------------------------------------- identity
# The load-bearing check: the two methods must agree weight for weight.
#
# A run cut short by the session budget reports `?` (Weight::Unknown) for the
# facets it did not reach, so a pair containing one is not comparable as a
# whole — but the weights both sides *did* resolve still must agree, and that
# partial comparison is where most of the evidence is. (The record-level
# `censored` flag is unusable here: `mark_censoring` reads `facetTime`, which
# the weigh records do not set — they carry `facetWeighTime`.)
def as_map(entries):
    """`label=w/w` -> {label: w/w}; labels contain `=`, so split at the last."""
    return {e.rpartition("=")[0]: e.rpartition("=")[2] for e in entries}


same = diff = partial_same = partial_diff = 0
examples = []
for key, v in both.items():
    if any(v[m].get("weights") is None for m in METHODS):
        continue
    maps = {m: as_map(v[m]["weights"]) for m in METHODS}
    unknown = any("?" in w for m in METHODS for w in maps[m].values())
    shared = set(maps[METHODS[0]]) & set(maps[METHODS[1]])
    mismatch = [l for l in shared
                if "?" not in maps[METHODS[0]][l] and "?" not in maps[METHODS[1]][l]
                and maps[METHODS[0]][l] != maps[METHODS[1]][l]]
    if unknown:
        # Compare only the facets both sides resolved exactly.
        if mismatch:
            partial_diff += 1
            if len(examples) < 8:
                examples.append((key, mismatch, maps, True))
        else:
            partial_same += 1
    elif mismatch:
        diff += 1
        if len(examples) < 8:
            examples.append((key, mismatch, maps, False))
    else:
        same += 1
skipped = partial_same + partial_diff

# ---------------------------------------------------------------- figure
fig, ax = plt.subplots(figsize=(3.9, 3.0))
for method, col in [("recompute", P.HARD), ("co-occurrence", P.EASY)]:
    xs = [r["n_facets"] for r in ok
          if r.get("method") == method and r.get("n_facets")
          and r.get("facetWeighProbes")]
    ys = [r["facetWeighProbes"] for r in ok
          if r.get("method") == method and r.get("n_facets")
          and r.get("facetWeighProbes")]
    ax.scatter(xs, ys, s=11, c=col, alpha=0.5, edgecolors="none",
               label=f"{LABEL[method]}  (n={len(xs)})")
fr = sorted({r["n_facets"] for r in ok if r.get("n_facets")})
if fr:
    ax.plot(fr, [x * x for x in fr], color=P.MUTED, lw=1.1, ls=(0, (4, 3)),
            label="$|F|^2$")
    ax.plot(fr, fr, color=P.MUTED, lw=1.1, ls=(0, (1, 2)), label="$|F|$")
ax.set_xscale("log")
ax.set_yscale("log")
ax.set_xlabel("open facets  |F|")
ax.set_ylabel("weigh probes")
ax.set_title("Weighing cost vs facet count", loc="left")
ax.legend(loc="upper left", fontsize=7)
P.despine(ax)
P.save(fig, "figR_weighing")

# ---------------------------------------------------------------- console
print(f"weigh records {len(wg)}; ok {len(ok)}; "
      f"instances with both methods {len(both)}")
hdr = ["k", "method", "runs", "|F|", "classify_ms", "probes", "weigh_ms",
       "within", "speedup p/t"]
print("  " + "  ".join(f"{h:>12}" for h in hdr))
for r in rows:
    print("  " + "  ".join(
        f"{str(c).replace(chr(92), '').replace('$', '').replace('times', 'x'):>12}"
        for c in r))
print(f"\nWEIGHT AGREEMENT over {len(both)} paired runs:")
print(f"   both complete, identical            : {same}")
print(f"   both complete, DISAGREE             : {diff}")
print(f"   one cut short, resolved parts agree : {partial_same}")
print(f"   one cut short, resolved parts DIFFER: {partial_diff}")
for key, mism, maps, was_partial in examples:
    print(f"   DISAGREE{' (partial)' if was_partial else ''} {key}: " + "; ".join(
        f"{l} rec={maps['recompute'][l]} co={maps['co-occurrence'][l]}" for l in mism[:3]))
print("wrote table3_weighing.{tex,csv}, figR_weighing.{pdf,png}")
