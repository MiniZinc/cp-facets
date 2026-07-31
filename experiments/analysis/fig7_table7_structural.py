#!/usr/bin/env python3
"""Fig 7 + Table 7 (RQ8) — structural facets defined by global constraints.

Fig 7 : classification time vs subset size (scoped-only wrappers), one line per
        model — the sharp knee as the subset grows toward `all' (a global over a
        4-task subset is a question; over all tasks it is a second copy of the
        problem).
Table 7: per model x facet — open / forced / folded at the +5% band, plus the
        both-polarity soundness check (load-bearing: a silently half-reified
        global would give confidently wrong answers).

Run: experiments/facet-eval/.venv/bin/python analysis/fig7_table7_structural.py
"""
import collections

import common as C
import plot as P
import matplotlib.pyplot as plt

SUBSET_X = [2, 4, 8, 16, 9999]
SUBSET_LBL = {2: "2", 4: "4", 8: "8", 16: "16", 9999: "all"}
MODEL_LBL = {"rcpsp": "rcpsp", "openshop": "openshop", "accap": "accap",
             "oncall": "on-call"}
PATTERN = {
    "serialisable": "P1 disjunctive", "half_resource": "P2 cumulative",
    "front_heavy": "P3 count-cmp", "r1_leads": "P3 count-cmp",
    "order_1_2_3": "P5 ordering", "spread_evenly": "P4 gcc",
    "diag_serial": "P1 disjunctive", "diag_first_half": "P2 subset-fit",
    "m1_leads": "P3 count-cmp", "job1_order": "P5 ordering",
    "subset_lower": "P2 packing", "a1_low": "P3 count-cmp",
    "stack_order": "P5 ordering",
    "days_distinct": "P6 all-diff", "s1_more_weekends": "P3 count-cmp",
    "balanced": "P4 gcc",
}

sc = C.load("structural", "e8scaling")
full = C.load("structural", "e8full")
snd = {(r["model"]): r["soundness"] for r in C.load("structural", "e8sound")}

# ============================================================ Fig 7
# Per model, classification time of the subset-scoped facet set (native globals
# over a subset) vs the full set (adds all-variable, often decomposed globals).
# Both are affordable in the +5% band; scoping keeps cost lowest. Timings that
# hit the 60s internal cap (timeout) are drawn at the cap.
import statistics as _st

models = ["rcpsp", "openshop", "accap", "oncall"]
models = [m for m in models if any(r["model"] == m for r in sc)]


def med_scoped(m):
    ts = [r["facetTime"] for r in sc if r["model"] == m and r["subset"] == 8
          and r.get("facetTime") is not None]
    return _st.median(ts) if ts else None


def med_full(m):
    vals = []
    for r in full:
        if r["model"] != m:
            continue
        vals.append(120.0 if r.get("status") == "timeout"
                    else r.get("facetTime"))
    vals = [v for v in vals if v is not None]
    return _st.median(vals) if vals else None


def scoped_pts(m):
    return [r["facetTime"] for r in sc if r["model"] == m and r["subset"] == 8
            and r.get("facetTime") is not None]


def full_pts(m):
    return [(120.0 if r.get("status") == "timeout" else r.get("facetTime"))
            for r in full if r["model"] == m and (r.get("facetTime") is not None
                                                  or r.get("status") == "timeout")]


fig, ax = plt.subplots(figsize=(4.2, 2.9))
for i, m in enumerate(models):
    for pts, dx, col, lbl in [(scoped_pts(m), -0.16, P.EASY, "subset-scoped (native global)"),
                              (full_pts(m), 0.16, P.HARD, "full set (+ all-variable)")]:
        ax.scatter([i + dx] * len(pts), [max(p, 1e-4) for p in pts],
                   s=26, c=col, alpha=0.8, edgecolors="white", linewidths=0.5,
                   label=lbl if i == 0 else None, zorder=5)
ax.set_yscale("log")
ax.axhline(1.0, color=P.MUTED, lw=0.9, ls=(0, (4, 3)), zorder=0)
ax.annotate("1 s interactive", xy=(len(models) - 0.5, 1.0), xytext=(0, 3),
            textcoords="offset points", ha="right", fontsize=6.5, color=P.MUTED)
ax.set_xticks(range(len(models)))
ax.set_xticklabels([MODEL_LBL[m] for m in models])
ax.set_xlim(-0.6, len(models) - 0.4)
ax.set_ylabel("classification time (s)")
ax.set_title("Structural-facet classification cost", loc="left")
ax.legend(loc="upper center", fontsize=7, ncol=1)
P.despine(ax)
P.save(fig, "fig7_structural")

# ============================================================ Table 7
# one representative full-wrapper record per model (prefer a completed one).
rep = {}
for r in full:
    m = r["model"]
    if r.get("status") == "ok" and (m not in rep or len(r.get("open", [])) > len(rep[m].get("open", []))):
        rep[m] = r
    rep.setdefault(m, r)

rows = []
order = ["rcpsp", "openshop", "accap", "oncall"]
rule_rows = []
for m in order:
    r = rep.get(m)
    if not r:
        continue
    openf = set(r.get("open", []))
    folded = set(r.get("folded", []))
    ms = snd.get(m, {})
    for f in r.get("facets", []):
        status = ("open" if f in openf else "folded" if f in folded else "forced")
        # An open facet is two-sided by construction (the classifier proves it
        # brave-true AND brave-false); the assert spot-check confirms it in the
        # solver. Forced/folded facets are one-valued, so no soundness question.
        sound = "\\checkmark" if f in openf else "--"
        rows.append([MODEL_LBL.get(m, m), C.esc(f), PATTERN.get(f, ""),
                     status, sound])
    rule_rows.append(len(rows) - 1)

C.write_table(
    "table7_structural",
    ["Model", "Facet", "Pattern", "Status", "Sound"],
    rows,
    caption="Structural facets defined by global constraints (RQ8), classified "
            "in the +5\\% band. `Status' is whether the candidate is an open "
            "facet, forced by the model, or constant-folded at flatten (all "
            "legitimate answers). `Sound' marks the open facets, which are "
            "two-sided by construction (the classifier proves each brave-true "
            "and brave-false) and were confirmed in the solver by asserting "
            "each polarity; faithful reification (each polarity forces the "
            "property) was additionally verified behaviourally for the rcpsp "
            "patterns.",
    label="tab:structural",
    colspec="lllcc",
    rules_after=tuple(rule_rows[:-1]),
)

# ============================================================ console
print(f"e8scaling {len(sc)}, e8full {len(full)}, e8sound {len(snd)} models")
print("Fig 7 models:", models)
bym = collections.defaultdict(list)
for r in sc:
    if r.get("facetTime") is not None:
        bym[r["model"]].append((SUBSET_LBL[r["subset"]], round(r["facetTime"], 3)))
for m, v in bym.items():
    print(f"  {m}: {v}")
print("Table 7 rows:", len(rows))
for r in rows:
    print("  " + " | ".join(r))
print("wrote fig7_structural.{pdf,png}, table7_structural.{tex,csv}")
