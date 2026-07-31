#!/usr/bin/env python3
"""Table 5 (RQ6) — do the accelerators earn their keep?

Three axes: the classification strategy, the resolution strategy used inside a
per-facet weighing recomputation, and the weighing *method* — whether weights
come from one shared co-occurrence relation or from a recomputation per facet
per polarity.

Every strategy and method reaches the SAME answer by construction, so the
comparison is purely probes and time. The stage records each run's facet (or
weight) list, so this script also checks that identity rather than assuming it:
a disagreement would be a correctness bug, not a slower accelerator.

Ratios are computed per instance against the shipped default (classification:
bundled; weighing strategy: phased; weighing method: co-occurrence) and then
aggregated, so a handful of hard instances cannot dominate the summary.

Run: experiments/facet-eval/.venv/bin/python analysis/table5_ablation.py
"""
import collections
import statistics as st

import common as C

DEFAULT = {"classify": "bundled", "weigh": "phased",
           "weigh-method": "co-occurrence"}
ORDER = {"classify": ["bundled", "phased", "per-candidate"],
         "weigh": ["phased", "per-candidate"],
         "weigh-method": ["co-occurrence", "recompute"]}
LABEL = {"bundled": "Bundled", "phased": "Phased per-candidate",
         "per-candidate": "Per-candidate",
         "co-occurrence": "Co-occurrence", "recompute": "Per-facet recompute"}
PHASES = ("classify", "weigh", "weigh-method")
# `weigh` varies the resolution strategy *inside* the per-facet recomputation;
# `weigh-method` varies whether that recomputation is used at all.
PHASE_LABEL = {"classify": "Classify", "weigh": "Weigh (strategy)",
               "weigh-method": "Weigh (method)"}

recs = C.load("ablate")
# Index by (phase, instance) -> {strategy: record}
by_inst = collections.defaultdict(dict)
for r in recs:
    by_inst[(r["phase"], r["problem"], r["instance"])][r["strategy"]] = r

# ---------------------------------------------------------------- agreement
# The load-bearing check: the strategy must not change the answer. Only
# comparable where every strategy completed without hitting its budget.
agree = collections.Counter()
disagree = []
for (phase, prob, inst), runs in by_inst.items():
    if len(runs) < len(ORDER[phase]):
        continue
    if any(r["status"] != "ok" or r.get("censored") for r in runs.values()):
        agree[(phase, "not comparable")] += 1
        continue
    sets = {s: tuple(r["facets"] or []) for s, r in runs.items()}
    if len(set(sets.values())) == 1:
        agree[(phase, "identical")] += 1
    else:
        agree[(phase, "DISAGREE")] += 1
        disagree.append((phase, prob, inst, sets))

# ---------------------------------------------------------------- table
rows = []
for phase in PHASES:
    base = DEFAULT[phase]
    for strategy in ORDER[phase]:
        probes, times, p_ratio, t_ratio = [], [], [], []
        for key, runs in by_inst.items():
            if key[0] != phase or strategy not in runs or base not in runs:
                continue
            r, b = runs[strategy], runs[base]
            if r["status"] != "ok" or b["status"] != "ok":
                continue
            p, t = r.get("facetProbes"), r.get("facetTime")
            pb, tb = b.get("facetProbes"), b.get("facetTime")
            if p is None or t is None:
                continue
            probes.append(p)
            times.append(t)
            if pb:
                p_ratio.append(p / pb)
            if tb and tb > 1e-3:      # ignore sub-millisecond noise in ratios
                t_ratio.append(t / tb)
        tag = "" if strategy != base else "~(default)"
        rows.append([
            f"{PHASE_LABEL[phase]} & {LABEL[strategy]}{tag}",
            len(probes),
            f"{st.median(probes):.0f}",
            f"{st.mean(probes):.0f}",
            f"{1000 * st.median(times):.0f}",
            f"{st.median(p_ratio):.2f}$\\times$" if p_ratio else "--",
            f"{st.median(t_ratio):.2f}$\\times$" if t_ratio else "--",
        ])

C.write_table(
    "table5_ablation",
    ["Phase & strategy", "$n$", "probes (med)", "probes (mean)",
     "time (med, ms)", "probes vs default", "time vs default"],
    rows,
    caption="Accelerator ablation (RQ6) over the 93 fully-navigable problems, "
            "at $k=32$ for classification and $k=8$ for weighing. Every "
            "strategy and method is result-identical by construction and "
            "verified so here, and ratios are per-instance medians against the "
            "shipped default.",
    label="tab:ablation",
    colspec="lrrrrrr",
    rules_after=(len(ORDER["classify"]),
                 len(ORDER["classify"]) + len(ORDER["weigh"])),
)

# ---------------------------------------------------------------- report
print("#" * 68)
print("# TABLE 5 — accelerator ablation (RQ6)")
print("#" * 68)
hdr = ["phase & strategy", "n", "p_med", "p_mean", "t_med_ms", "probes/def", "time/def"]
print("  " + "  ".join(f"{h:>18}" if i == 0 else f"{h:>10}" for i, h in enumerate(hdr)))
for r in rows:
    cells = [str(c).replace("\\times", "x").replace("$", "").replace("~", " ")
             for c in r]
    print("  " + "  ".join(f"{c:>18}" if i == 0 else f"{c:>10}"
                           for i, c in enumerate(cells)))

print("\n" + "#" * 68)
print("# CROSS-STRATEGY AGREEMENT (the ablation doubles as a correctness check)")
print("#" * 68)
for phase in PHASES:
    ident = agree[(phase, "identical")]
    bad = agree[(phase, "DISAGREE")]
    skipped = agree[(phase, "not comparable")]
    print(f"   {phase:9}: {ident} identical, {bad} disagreeing, "
          f"{skipped} not comparable (a run was capped or failed)")
for phase, prob, inst, sets in disagree[:10]:
    print(f"      DISAGREE {phase} {prob}/{inst}: "
          + "; ".join(f"{s}={len(v)}" for s, v in sets.items()))
