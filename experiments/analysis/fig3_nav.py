#!/usr/bin/env python3
"""Fig 3 + Table 4 (RQ3, the interactivity claim).

Fig 3A: ECDF of per-navigation-step latency, split by underlying solve hardness
        (time to first feasible solution of the relaxation, <=1s vs >1s).
Fig 3B: per-step latency vs stack depth (median + IQR) — the predicted decline.
Table 4: fraction of steps per interactivity band (pooled + by hardness) — the
        headline number.

Run: experiments/facet-eval/.venv/bin/python analysis/fig3_nav.py
"""
import collections
import statistics as st

import common as C
import plot as P
import matplotlib.pyplot as plt

HARD_CUT = 1.0   # solve_s > 1s counts as a hard instance

# ------------------------------------------------------------------- source
# Two generations of E3 data:
#   nav.jsonl      the real thing — five random walks of up to ten asserts per
#                  instance, each step's facet drawn from the ones open at that
#                  point, and every step carrying the session's own step
#                  counter, so a duplicated block is visible in the data.
#   scaling.jsonl  the original inline walk: one walk, depth 5, asserting
#                  candidate indices 0..4 blind. Needs the phantom filter
#                  below. Used only until the nav stage has been run.
NEW_NAV = C.exists("nav")
if NEW_NAV:
    nav = [r for r in C.load("nav", "nav") if r.get("n_steps")]
else:
    nav = [r for r in C.load("scaling", "nav") if r["status"] == "ok"]
cov = {(r["problem"], r["instance"]): r for r in C.load("coverage")}


def hardness(r):
    cv = cov.get((r["problem"], r["instance"]))
    s = cv.get("solve_s") if cv else None
    if s is None:
        return None
    return "hard" if s > HARD_CUT else "easy"


# ------------------------------------------------------- PHANTOM STEP FILTER
# The walk script asserts candidate indices 0..4 blind. When an index is not a
# current facet (it was forced from the start, or an earlier assert closed it)
# the CLI REJECTS the assert -- but still emits a `facetStep` block, because
# `dispatch_assert` sets `report = StatKind::Step` unconditionally and
# `print_step_statistics` then reprints the *previous* step's `last_step`
# stats verbatim. The harness's regex cannot tell that block from a real one.
#
# Such a phantom is therefore a byte-identical copy of the step before it, or
# `(probes=0, time=0.0)` when the very first assert was rejected (nothing has
# been measured yet). Both are recoverable after the fact, and no genuine pair
# of steps collides: `time` carries nanosecond resolution.
#
# Verified against the CLI: `assert 0 true` twice on the laptop fixture prints
# the identical block the second time. Fix belongs in `dispatch_assert` (only
# report a step when the assert succeeded); until then, filter here.
def real_steps(r):
    """Every genuine step of a record, each tagged with its 1-based depth.

    The new stage records depth per step (and asserts only facets that are
    open, so nothing is rejected); the old one needs the filter.
    """
    if NEW_NAV:
        return [dict(s, depth=s.get("depth") or i + 1)
                for walk in r.get("walks", [])
                for i, s in enumerate(walk)]
    out, prev = [], None
    for s in r.get("steps", []):
        if s["probes"] == 0 and s["time"] == 0.0:
            prev = s
            continue
        if prev is not None and (s["probes"], s["time"]) == (prev["probes"],
                                                             prev["time"]):
            prev = s
            continue
        out.append(dict(s, depth=len(out) + 1))
        prev = s
    return out


STEPS = {id(r): real_steps(r) for r in nav}
n_raw = sum(len(r.get("steps", [])) or sum(len(w) for w in r.get("walks", []))
            for r in nav)
n_real = sum(len(v) for v in STEPS.values())

# step lists
pooled, easy, hard = [], [], []
for r in nav:
    ts = [s["time"] for s in STEPS[id(r)]]
    pooled += ts
    h = hardness(r)
    if h == "easy":
        easy += ts
    elif h == "hard":
        hard += ts

# latency & IQR vs depth (pooled). Depth is the assertion's position on the
# stack: a rejected assert pushes nothing, and each walk restarts from empty.
depth = collections.defaultdict(list)
for r in nav:
    for s in STEPS[id(r)]:
        depth[s["depth"]].append(s["time"])
depths = sorted(depth)
med = [st.median(depth[d]) for d in depths]
q1 = [C.pct(depth[d], 25) for d in depths]
q3 = [C.pct(depth[d], 75) for d in depths]

# ----------------------------------------------------------------- figure
fig, (axA, axB) = plt.subplots(1, 2, figsize=(7.0, 2.7))

# Panel A: ECDF by hardness
for lbl, data, col in [("solve <=1s (easy)", easy, P.EASY),
                       ("solve >1s (hard)", hard, P.HARD)]:
    xs, ys = P.ecdf(data)
    axA.step(xs, ys, where="post", color=col, label=f"{lbl}  (n={len(data)})")
axA.set_xscale("log")
axA.set_xlim(2e-3, 100)
axA.set_ylim(0, 1)
P.mark_bands(axA)
axA.set_xlabel("navigation-step latency (s)")
axA.set_ylabel("fraction of steps ≤ x")
axA.set_title("A  per-step latency (by solve hardness)", loc="left")
axA.legend(loc="upper left", bbox_to_anchor=(0.02, 0.92))
P.despine(axA)

# Panel B: latency vs depth
axB.fill_between(depths, q1, q3, color=P.INK, alpha=0.12, lw=0,
                 label="IQR (p25–p75)")
axB.plot(depths, med, color=P.INK, marker="o", ms=5, label="median")
axB.set_yscale("log")
axB.set_xticks(depths)
axB.axhline(1.0, color=P.MUTED, lw=0.8, ls=(0, (3, 3)), zorder=0)
axB.annotate("1 s", xy=(depths[-1], 1.0), xytext=(2, 2),
             textcoords="offset points", fontsize=7, color=P.MUTED)
axB.set_xlabel("stack depth (assert #)")
axB.set_ylabel("step latency (s)")
axB.set_title("B  latency falls with depth", loc="left")
axB.legend(loc="upper right")
P.despine(axB)

P.save(fig, "fig3_nav")

# ----------------------------------------------------------------- table 4
def band_row(name, ts):
    n = len(ts)
    if not n:                      # a segment can be empty on a scoped re-run
        return [name, 0] + ["--"] * 7
    def f(c):
        return f"{100 * sum(1 for t in ts if t < c) / n:.0f}\\%"
    ge10 = sum(1 for t in ts if t >= 10)
    return [name, n, f(0.1), f(1.0), f(10.0),
            f"{100 * ge10 / n:.0f}\\%",
            f"{st.median(ts) * 1000:.0f}",
            f"{C.pct(ts, 90) * 1000:.0f}",
            f"{C.pct(ts, 99) / 1:.1f}"]


rows = [band_row("All steps", pooled),
        band_row("Easy (solve $\\leq$1s)", easy),
        band_row("Hard (solve $>$1s)", hard)]

C.write_table(
    "table4_interactivity",
    ["Steps", "$n$", "$<$100ms", "$<$1s", "$<$10s", "$\\geq$10s",
     "median (ms)", "p90 (ms)", "p99 (s)"],
    rows,
    caption="Navigation-step latency by interactivity band (RQ3). A step is one "
            f"assert$\\rightarrow$recompute, over {len(nav)} instances walked "
            f"{'five times to depth ten' if NEW_NAV else 'once to depth five'}. "
            "`Easy'/`Hard' split instances by the time to first feasible "
            f"solution of the relaxation. The headline: {rows[0][3]} of all "
            f"{len(pooled)} steps are interactive ($<$1s) and {rows[0][4]} "
            f"tolerable ($<$10s); on easy instances {rows[1][3]}/{rows[1][4]}.",
    label="tab:interactivity",
    colspec="lrrrrrrrr",
    rules_after=(0,),
)

# ----------------------------------------------------------------- console
print(f"source: {'nav.jsonl (randomised walks)' if NEW_NAV else 'scaling.jsonl (inline index-order walk)'}")
print(f"nav-ok instances {len(nav)}: {n_raw} facetStep blocks -> {n_real} real "
      f"steps ({n_raw - n_real} phantom blocks from rejected asserts dropped; "
      f"{sum(1 for r in nav if not STEPS[id(r)])} instances left with none)")
print(f"steps {len(pooled)} (easy {len(easy)}, hard {len(hard)}, "
      f"unknown-hardness {len(pooled) - len(easy) - len(hard)})")
print("  real steps per instance: "
      + str(sorted(collections.Counter(len(v) for v in STEPS.values()).items())))
hdr = ["segment", "n", "<100ms", "<1s", "<10s", ">=10s", "med_ms", "p90_ms", "p99_s"]
print("  " + "  ".join(f"{h:>8}" for h in hdr))
for r in rows:
    print("  " + "  ".join(f"{str(c).replace(chr(92),'').replace('%','%'):>8}" for c in r))
print("depth medians (ms):", [f"{m*1000:.0f}" for m in med])
print("wrote fig3_nav.{pdf,png}, table4_interactivity.{tex,csv}")
