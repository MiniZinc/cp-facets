#!/usr/bin/env python3
"""Fig 4 + Table 2 (RQ4, integer facet chains).

Fig 4: chain probes vs rung count for chains that fully resolve, against the
       binary-search bound (2 log2 n) and the naive rung-by-rung reference (n).
Table 2  (outcomes): the honest funnel — how many chains resolve, are
       domain-capped, or time out; oracle correctness; probe efficiency; and
       chain time vs branch-and-bound time.
Table 2b (examples): per-problem resolved chains spanning the timing range,
       including the slow-tail `honesty' cases. Full 79-row set -> CSV.

Run: experiments/facet-eval/.venv/bin/python analysis/fig4_chains.py
"""
import csv
import math
import statistics as st

import common as C
import plot as P
import matplotlib.pyplot as plt

ch = C.load("chain", "chain")
opt = {(r["problem"], r["instance"]): r for r in C.load("band", "optimise")}
ok = [r for r in ch if r["status"] == "ok"]
unc = [r for r in ok if not r.get("capped")]
capped = [r for r in ok if r.get("capped")]
resolved = [r for r in unc if r.get("vmin") is not None
            and r.get("vmax") is not None and not r.get("partial")]
partial_or_to = [r for r in unc if r not in resolved]

# clean timing set: resolved chains on proved-optimal instances
clean = []
for r in resolved:
    o = opt.get((r["problem"], r["instance"]))
    if o and o.get("proved_optimal") and o.get("solve_s") is not None and r.get("wall_s"):
        endpoint = r["vmin"] if r["kind"] == "min" else r["vmax"]
        clean.append((r, o, endpoint == o["incumbent"]))

# ============================================================ Fig 4
pr = [(r["rungs"], r["facetChainProbes"]) for r in resolved
      if r.get("rungs", 0) > 1 and "facetChainProbes" in r]
xs = [n for n, _ in pr]
ys = [p for _, p in pr]
ref_n = sorted(set(xs))
fig, ax = plt.subplots(figsize=(3.7, 2.9))
ax.plot(ref_n, ref_n, color=P.MUTED, lw=1.2, ls=(0, (1, 2)),
        label="rung-by-rung (n)")
ax.plot(ref_n, [2 * math.log2(n) for n in ref_n], color=P.HARD, lw=1.6,
        ls=(0, (5, 3)), label="binary search (2 log$_2$n)")
ax.scatter(xs, ys, s=16, c=P.EASY, alpha=0.7, edgecolors="none",
           label=f"measured (n={len(pr)})", zorder=5)
ax.set_xscale("log")
ax.set_yscale("log")
ax.set_xlabel("rungs  (objective domain size)")
ax.set_ylabel("chain probes")
ax.set_title("Chain probes vs rungs", loc="left")
ax.legend(loc="upper left", fontsize=7)
P.despine(ax)
P.save(fig, "fig4_chains")

# ============================================================ Table 2 outcomes
n_att = len(ch)
oracle = sum(1 for _, _, m in clean if m)
ratios = [r["wall_s"] / o["solve_s"] for r, o, _ in clean if o["solve_s"] > 0.05]
probe_ratio = st.median(p / (2 * math.log2(n)) for n, p in pr)


def f2(n, d):
    return f"{n}/{d} ({100*n/d:.0f}\\%)"


out_rows = [
    ["Chains attempted (min/max instances)", str(n_att)],
    ["\\quad resolved in budget", f2(len(resolved), n_att)],
    ["\\quad domain-capped ($>$512 rungs)", f2(len(capped), n_att)],
    ["\\quad partial / timed out", f2(len(partial_or_to), n_att)],
    ["Oracle $v_{\\min}/v_{\\max}=$ proven optimum", f2(oracle, len(clean))],
    ["Probes vs binary-search bound", f"{probe_ratio:.2f}$\\times$ (median)"],
    ["Chain time vs branch-and-bound",
     f"{st.median(ratios):.1f}$\\times$ median "
     f"({C.pct(ratios,10):.1f}--{C.pct(ratios,90):.1f}$\\times$ p10--p90)"],
]
C.write_table(
    "table2_chain_outcomes",
    ["Integer chain outcome (RQ4)", "Value"],
    out_rows,
    caption="Integer facet chains across the suite. Chains are probe-efficient "
            "(0.79$\\times$ the binary-search bound) and always correct when "
            "they resolve, but only 18\\% resolve within the 60s budget: most "
            "objectives exceed the 512-rung domain cap. Where a chain resolves "
            "and branch-and-bound proves the same optimum, the two cost about "
            "the same (median 1.1$\\times$), not the 33$\\times$ the pilot "
            "suggested.",
    label="tab:chain-outcomes",
    colspec="lr",
    rules_after=(3,),
)

# ============================================================ Table 2b examples
clean_sorted = sorted(clean, key=lambda x: x[0]["wall_s"] / max(x[1]["solve_s"], .01))
# curated: evenly spaced across the ratio spectrum, plus the extreme tail
idx = sorted(set([round(i * (len(clean_sorted) - 1) / 11) for i in range(12)]
                 + [len(clean_sorted) - 1]))
pick = [clean_sorted[i] for i in idx]


def erow(r, o, m):
    ratio = r["wall_s"] / o["solve_s"] if o["solve_s"] > 0.005 else None
    return [C.esc(r["problem"]), str(r["rungs"]), str(r["facetChainProbes"]),
            f"[{r['vmin']},{r['vmax']}]", f"{r['wall_s']:.2f}", f"{o['solve_s']:.2f}",
            f"{ratio:.1f}$\\times$" if ratio is not None else "--",
            "\\checkmark" if m else "$\\times$"]


C.write_table(
    "table2_chain_examples",
    ["Problem", "rungs", "probes", "band $[v_{\\min},v_{\\max}]$",
     "chain (s)", "B\\&B (s)", "ratio", "opt"],
    [erow(*c) for c in pick],
    caption="Resolved integer chains spanning the cost spectrum (RQ4). `ratio' "
            "is chain-resolution time over branch-and-bound time for the same "
            "endpoint; `opt' checks the chain endpoint equals the proven "
            "optimum. Probe counts stay in the single/low-double digits even at "
            "hundreds of rungs.",
    label="tab:chain-examples",
    colspec="lrrrrrrc",
)

# full 79-row appendix CSV
with open(C.OUT / "table2_chains_full.csv", "w", newline="") as f:
    w = csv.writer(f)
    w.writerow(["problem", "instance", "kind", "rungs", "probes", "vmin", "vmax",
                "chain_s", "bnb_s", "ratio", "opt_match"])
    for r, o, m in clean_sorted:
        ratio = r["wall_s"] / o["solve_s"] if o["solve_s"] > 0.005 else ""
        w.writerow([r["problem"], r["instance"], r["kind"], r["rungs"],
                    r["facetChainProbes"], r["vmin"], r["vmax"],
                    f"{r['wall_s']:.3f}", f"{o['solve_s']:.3f}",
                    f"{ratio:.2f}" if ratio != "" else "", m])

# ---- console ----
print(f"attempted {n_att}, ok {len(ok)}, resolved {len(resolved)}, "
      f"capped {len(capped)}, partial/to {len(partial_or_to)}")
print(f"oracle {oracle}/{len(clean)}, probe-ratio {probe_ratio:.2f}x, "
      f"timing median {st.median(ratios):.1f}x")
print("Table 2b picks:", [r["problem"] for r, _, _ in pick])
print("wrote fig4_chains, table2_chain_outcomes, table2_chain_examples, "
      "table2_chains_full.csv")
