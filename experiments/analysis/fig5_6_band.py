#!/usr/bin/env python3
"""Fig 5 + Fig 6 + Table 6 (RQ7, the near-optimal band — the paper's setting).

Fig 5: remaining decision freedom vs optimality tolerance (fraction of candidate
       facets still open). Aggregate median+IQR over instances whose
       classification COMPLETES at all tolerances, plus named exemplars.
Fig 6: classification latency vs tolerance, split by solve hardness (proved vs
       budget-bound) — proved instances are interactive and get cheaper as the
       band widens; budget-bound instances sit pinned at the internal cap.
Table 6: per candidate/control model, freedom at each tolerance + worst-case
       classification latency.

Censoring: do_band labels a run `ok` even when classification hit the 60s
internal cap and returned a partial/empty facet count (facetTime>=57s). Those
counts are unreliable, so the FREEDOM analysis uses only completed runs; the
LATENCY analysis keeps them (they legitimately sit at the cap).

Run: experiments/facet-eval/.venv/bin/python analysis/fig5_6_band.py
"""
import collections
import statistics as st

import common as C
import plot as P
import matplotlib.pyplot as plt

TOL = [0.0, 0.01, 0.05, 0.10, 0.25]
XPOS = list(range(len(TOL)))              # even categorical spacing
XLAB = [f"{int(t*100)}%" for t in TOL]
CAP = 57.0                                # facetTime>=57s => cut short at cap

band = C.load("band", "band")
opt = {(r["problem"], r["instance"]): r for r in C.load("band", "optimise")}


def completed(r):
    return (r["status"] == "ok" and r.get("n_facets") is not None
            and r.get("injected") and r.get("facetTime", 1e9) < CAP)


# ---- reliable freedom curves (completed at ALL tolerances) ----------------
frac = collections.defaultdict(dict)
for r in band:
    if completed(r):
        frac[(r["problem"], r["instance"])][r["tolerance"]] = \
            r["n_facets"] / r["injected"]
full = [k for k, v in frac.items() if len(v) == len(TOL)]
mono = sum(1 for k in full
           if all(frac[k][a] <= frac[k][b] for a, b in zip(TOL, TOL[1:])))
agg_med = [st.median([frac[k][t] for k in full]) for t in TOL]
agg_q1 = [C.pct([frac[k][t] for k in full], 25) for t in TOL]
agg_q3 = [C.pct([frac[k][t] for k in full], 75) for t in TOL]

# ---- exemplars: contrast a model that stays partly closed with one that opens
CAND = ["rcpsp", "openshop", "accap", "steelmillslab", "gbac",
        "on-call-rostering", "carpet-cutting", "fjsp", "team-assignment"]
CTRL = ["mrcpsp", "mspsp", "elitserien"]

cinsts = []
for m in CAND:
    insts = sorted({k[1] for k in full if k[0] == m})
    if not insts:
        continue
    inst = insts[-1]
    c = frac[(m, inst)]
    cinsts.append({"m": m, "inst": inst, "ys": [c[t] for t in TOL],
                   "start": c[0.0], "end": c[0.25], "gain": c[0.25] - c[0.0]})
low = min(cinsts, key=lambda d: d["end"])          # stays most closed at 25%
rise = max((d for d in cinsts if d is not low), key=lambda d: d["gain"])
exemplars = [low, rise]

# ============================================================ Fig 5
fig, ax = plt.subplots(figsize=(3.6, 2.8))
ax.fill_between(XPOS, agg_q1, agg_q3, color=P.INK, alpha=0.10, lw=0,
                label=f"all completed (n={len(full)}), IQR")
ax.plot(XPOS, agg_med, color=P.INK, marker="o", ms=5, lw=2.4, label="median")
# low exemplar: label at right end (below the 1.0 crowd)
ax.plot(XPOS, low["ys"], color=P.SERIES[1], marker="o", ms=3.5, lw=1.5)
ax.annotate(low["m"], xy=(XPOS[-1], low["ys"][-1]), xytext=(4, 0),
            textcoords="offset points", va="center", ha="left",
            fontsize=7, color=P.SERIES[1])
# rise exemplar: label at left start (opposite corner)
ax.plot(XPOS, rise["ys"], color=P.SERIES[2], marker="o", ms=3.5, lw=1.5)
ax.annotate(rise["m"], xy=(XPOS[0], rise["ys"][0]), xytext=(-4, 0),
            textcoords="offset points", va="center", ha="right",
            fontsize=7, color=P.SERIES[2])
ax.annotate("all 216 completed\ncurves monotone", xy=(0.66, 0.30),
            xycoords="axes fraction", fontsize=7, color=P.INK2, ha="center",
            bbox=dict(boxstyle="round,pad=0.3", fc="white", ec=P.GRID, lw=0.6))
ax.set_xticks(XPOS)
ax.set_xticklabels(XLAB)
ax.set_xlim(-0.5, len(TOL) - 0.5)
ax.set_ylim(0, 1.04)
ax.set_xlabel("optimality tolerance")
ax.set_ylabel("fraction of candidate facets open")
ax.set_title("Decision freedom vs tolerance", loc="left")
ax.legend(loc="lower left", fontsize=7)
P.despine(ax)
P.save(fig, "fig5_freedom")

# ============================================================ Fig 6
fig, ax = plt.subplots(figsize=(3.5, 2.8))
grp = {("proved", t): [] for t in TOL}
grp.update({("bb", t): [] for t in TOL})
for r in band:
    if r["status"] != "ok" or "facetTime" not in r:
        continue
    o = opt.get((r["problem"], r["instance"]))
    if not o or o.get("status") != "ok":
        continue
    key = ("proved" if o.get("proved_optimal") else "bb", r["tolerance"])
    grp[key].append(r["facetTime"])
for lbl, tag, col in [("proved optimal", "proved", P.EASY),
                      ("budget-bound", "bb", P.HARD)]:
    med = [st.median(grp[(tag, t)]) for t in TOL]
    ax.plot(XPOS, med, color=col, marker="o", ms=5, label=lbl)
for y, t in [(0.1, "100 ms"), (1.0, "1 s"), (10.0, "10 s"), (60.0, "60 s cap")]:
    ax.axhline(y, color=P.MUTED, lw=0.8, ls=(0, (3, 3)), zorder=0)
    ax.annotate(t, xy=(0, y), xytext=(1, 2), textcoords="offset points",
                fontsize=6.5, color=P.MUTED)
ax.set_yscale("log")
ax.set_xticks(XPOS)
ax.set_xticklabels(XLAB)
ax.set_xlabel("optimality tolerance")
ax.set_ylabel("classification latency (s)")
ax.set_title("Band cost by solve hardness", loc="left")
ax.legend(loc="center right", fontsize=7.5)
P.despine(ax)
P.save(fig, "fig6_band_latency")

# ============================================================ Table 6
def cell(prob, inst, t):
    """facets-open cell; mark censored (cut short at cap) rather than showing 0."""
    r = next((x for x in band if x["problem"] == prob and x["instance"] == inst
              and x["tolerance"] == t), None)
    if not r or r["status"] != "ok" or r.get("n_facets") is None:
        st_ = r["status"] if r else "--"
        return {"band-infeasible": "infeas", "no-candidates": "--",
                "timeout": "cap"}.get(st_, "--")
    if r.get("facetTime", 0) >= CAP:
        return "cap"          # classification cut short: count unreliable
    return str(r["n_facets"])


def worst_latency(prob, inst):
    ts = [r["facetTime"] for r in band
          if r["problem"] == prob and r["instance"] == inst
          and r["status"] == "ok" and "facetTime" in r]
    return max(ts) if ts else None


rows = []
for group in (CAND, CTRL):
    for m in group:
        insts = sorted({r["instance"] for r in band if r["problem"] == m})
        if not insts:
            continue
        # prefer an instance with a reliable full curve; else the largest present
        cands = [i for i in insts if (m, i) in full] or insts
        inst = cands[-1]
        o = opt.get((m, inst), {})
        proved = o.get("proved_optimal")
        opt_lbl = "proved" if proved else "budget" if proved is not None else "?"
        inc = o.get("incumbent")
        wl = worst_latency(m, inst)
        rows.append([C.esc(m), C.esc(inst), opt_lbl,
                     str(inc) if inc is not None else "--"]
                    + [cell(m, inst, t) for t in TOL]
                    + [f"{wl:.1f}" if wl is not None else "--"])
    rows.append(None)  # group separator marker
rows = [r for r in rows if r is not None]
rule_after = len(CAND) - 1  # midrule between candidates and controls

C.write_table(
    "table6_band",
    ["Model", "Instance", "Opt", "Incumbent",
     "0\\%", "1\\%", "5\\%", "10\\%", "25\\%", "worst (s)"],
    rows,
    caption="Near-optimal band (RQ7), per model on its largest measured "
            "instance. `Opt' = whether the 300s optimise proved optimality or "
            "returned a budget-bound incumbent. Middle columns give the number "
            "of candidate facets left open at each optimality tolerance "
            "(`cap' = classification cut short at the 60s internal limit, so the "
            "count is unreliable). Last column is the worst classification "
            "latency across tolerances. Controls (proved-easy) below the rule.",
    label="tab:band",
    colspec="llccrrrrrr",
    rules_after=(rule_after,),
)

# ---- console ----
print(f"reliable full freedom curves: {len(full)};  monotone {mono}/{len(full)} "
      f"({100*mono/len(full):.0f}%)")
print("aggregate fraction-open:", [f"{v:.2f}" for v in agg_med])
print("exemplars:", [(d["m"], d["inst"], round(d["start"], 2), round(d["end"], 2))
                     for d in exemplars])
print("Table 6 rows:")
for r in rows:
    print("  " + " | ".join(str(c) for c in r))
print("wrote fig5_freedom, fig6_band_latency, table6_band")
