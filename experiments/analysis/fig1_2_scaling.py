#!/usr/bin/env python3
"""Fig 1 + Fig 2 (RQ2, initial classification cost vs |L| and instance size).

Fig 1A: classification time vs candidate count k (median + IQR), split by solve
        hardness.
Fig 1B: probes vs k (median + IQR) with a linear-in-k reference — probes grow
        sublinearly (harvesting + bundling), so cost is per-probe-driven.
Fig 2 : classification time vs instance size (constraints) at k=32, coloured by
        solve hardness — cost tracks hardness, not raw size.

Run: experiments/facet-eval/.venv/bin/python analysis/fig1_2_scaling.py
"""
import statistics as st

import common as C
import plot as P
import matplotlib.pyplot as plt

K = [8, 16, 32, 64, 128, 256]
HARD_CUT = 1.0

sc = [r for r in C.load("scaling", "scaling")
      if r["status"] == "ok" and "facetTime" in r]
cov = {(r["problem"], r["instance"]): r for r in C.load("coverage")}


def hardness(r):
    cv = cov.get((r["problem"], r["instance"]))
    s = cv.get("solve_s") if cv else None
    return None if s is None else ("hard" if s > HARD_CUT else "easy")


def series(key, kk, pred=lambda r: True):
    return [r[key] for r in sc if r["k"] == kk and pred(r)]


# ============================================================ Fig 1
fig, (axA, axB) = plt.subplots(1, 2, figsize=(7.0, 2.8))

# Panel A: time vs k, easy/hard
for lbl, tag, col in [("solve ≤1s (easy)", "easy", P.EASY),
                      ("solve >1s (hard)", "hard", P.HARD)]:
    med, q1, q3 = [], [], []
    for k in K:
        ts = series("facetTime", k, lambda r: hardness(r) == tag)
        med.append(st.median(ts) if ts else None)
        q1.append(C.pct(ts, 25) if ts else None)
        q3.append(C.pct(ts, 75) if ts else None)
    axA.plot(K, med, color=col, marker="o", ms=4, label=lbl)
    axA.fill_between(K, q1, q3, color=col, alpha=0.12, lw=0)
axA.set_xscale("log", base=2)
axA.set_yscale("log")
axA.set_xticks(K)
axA.set_xticklabels(K)
for y, t in [(1.0, "1 s"), (10.0, "10 s")]:
    axA.axhline(y, color=P.MUTED, lw=0.8, ls=(0, (3, 3)), zorder=0)
    axA.annotate(t, xy=(K[0], y), xytext=(1, 2), textcoords="offset points",
                 fontsize=6.5, color=P.MUTED)
axA.set_xlabel("candidate count  k")
axA.set_ylabel("classification time (s)")
axA.set_title("A  time vs |L|  (by solve hardness)", loc="left")
axA.legend(loc="upper left", fontsize=7.5)
P.despine(axA)

# Panel B: probes vs k, with a linear reference
pmed = [st.median(series("facetProbes", k)) for k in K]
pq1 = [C.pct(series("facetProbes", k), 25) for k in K]
pq3 = [C.pct(series("facetProbes", k), 75) for k in K]
axB.fill_between(K, pq1, pq3, color=P.INK, alpha=0.12, lw=0, label="IQR")
axB.plot(K, pmed, color=P.INK, marker="o", ms=4, label="median probes")
lin = [pmed[0] * k / K[0] for k in K]
axB.plot(K, lin, color=P.MUTED, lw=1.2, ls=(0, (4, 3)), label="linear in k (ref)")
axB.set_xscale("log", base=2)
axB.set_yscale("log")
axB.set_xticks(K)
axB.set_xticklabels(K)
axB.set_xlabel("candidate count  k")
axB.set_ylabel("probes")
axB.set_title("B  probes grow sublinearly", loc="left")
axB.legend(loc="upper left", fontsize=7.5)
P.despine(axB)
P.save(fig, "fig1_scaling")

# ============================================================ Fig 2
fig, ax = plt.subplots(figsize=(3.6, 2.9))
for tag, col, lbl in [("easy", P.EASY, "solve ≤1s"),
                      ("hard", P.HARD, "solve >1s")]:
    xs, ys = [], []
    for r in sc:
        if r["k"] != 32 or hardness(r) != tag:
            continue
        cv = cov.get((r["problem"], r["instance"]))
        if cv and cv.get("n_constraints"):
            xs.append(cv["n_constraints"])
            ys.append(r["facetTime"])
    ax.scatter(xs, ys, s=12, c=col, alpha=0.55, edgecolors="none", label=lbl)
ax.set_xscale("log")
ax.set_yscale("log")
for y, t in [(1.0, "1 s"), (60.0, "60 s cap")]:
    ax.axhline(y, color=P.MUTED, lw=0.8, ls=(0, (3, 3)), zorder=0)
    ax.annotate(t, xy=(1, y), xytext=(1, 2), textcoords="offset points",
                fontsize=6.5, color=P.MUTED)
ax.set_xlabel("instance size (# constraints)")
ax.set_ylabel("classification time at k=32 (s)")
ax.set_title("Cost tracks hardness, not size", loc="left")
ax.legend(loc="lower right", fontsize=7.5)
P.despine(ax)
P.save(fig, "fig2_size")

# ---- console ----
print("time vs k (median):", [f"{st.median(series('facetTime',k)):.2f}" for k in K])
print("probes vs k (median):", pmed)
print("linear-in-k ref at endpoints:", round(lin[0], 1), "->", round(lin[-1], 1),
      "  measured:", pmed[0], "->", pmed[-1])
print("wrote fig1_scaling, fig2_size")
