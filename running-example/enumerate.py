#!/usr/bin/env python3
"""Brute-force ground truth for the running example of the paper (fleet.mzn).

Enumerates all 3^6 assignments, keeps the solutions, and prints every number
the paper's examples rely on: the solution table, the classification of each
property, facet-counting weights, the navigation scenarios (tracks and
redirections), the interval facets and the near-optimal band.

Independent of the solver on purpose: the Huub transcript (huub_session.txt)
must agree with this output.
"""
import itertools

CUST = "ABCDEF"
VANS = (1, 2, 3)
DEMAND = dict(zip(CUST, [2, 1, 1, 3, 1, 6]))
CAP = {1: 8, 2: 6, 3: 2}
POS = dict(zip(CUST, [3, 6, 1, 2, 2, 7]))

BOOL = {
    "use_v3": lambda s: any(s[c] == 3 for c in CUST),
    "same_AD": lambda s: s["A"] == s["D"],
    "same_CF": lambda s: s["C"] == s["F"],
    "same_AF": lambda s: s["A"] == s["F"],
    "F_on_v1": lambda s: s["F"] == 1,
    "same_BE": lambda s: s["B"] == s["E"],
    "use_v2": lambda s: any(s[c] == 2 for c in CUST),
    "same_DF": lambda s: s["D"] == s["F"],
    "alldiff_ACD": lambda s: len({s["A"], s["C"], s["D"]}) == 3,
}
INT = {
    # each used van drives out to its farthest customer and back
    "cost": lambda s: 2 * sum(max([POS[c] for c in CUST if s[c] == v], default=0) for v in VANS),
    "spread": lambda s: 3 - len({s["A"], s["C"], s["D"]}),
}
# The five candidates used for navigation/weights in the main storyline.
CORE = ["use_v3", "same_AD", "same_CF", "same_AF", "F_on_v1"]


def solutions():
    out = []
    for a in itertools.product(VANS, repeat=6):
        s = dict(zip(CUST, a))
        if s["B"] != s["E"]:
            continue
        if any(sum(DEMAND[c] for c in CUST if s[c] == v) > CAP[v] for v in VANS):
            continue
        out.append(s)
    out.sort(key=lambda s: (INT["cost"](s), code(s)))
    return out


def code(s):
    return "".join(str(s[c]) for c in CUST)


def lit(l):
    return ("" if l[1] else "¬") + l[0]


def restrict(sols, track):
    return [s for s in sols if all(BOOL[n](s) == b for n, b in track)]


def classify(sols, names):
    res = {}
    for n in names:
        vals = {BOOL[n](s) for s in sols}
        res[n] = ("facet" if len(vals) == 2 else
                  "forced-true" if vals == {True} else
                  "forced-false" if vals == {False} else "unsat")
    return res


def open_facets(sols, names):
    return [n for n, c in classify(sols, names).items() if c == "facet"]


def ids(sols, subset):
    return "{" + ", ".join(f"S{sols.index(s) + 1}" for s in subset) + "}"


def main():
    sols = solutions()
    names = list(BOOL)

    print(f"INSTANCE  demand={DEMAND} cap={CAP} pos={POS}")
    print(f"          {len(sols)} solutions (of 3^6 = 729 assignments)\n")

    print("SOLUTION TABLE (van of customers A..F; sorted by cost)")
    print("      veh     " + " ".join(f"{n[:7]:>7}" for n in names) + "   cost  spread")
    for i, s in enumerate(sols, 1):
        print(f"  S{i:<2} {code(s)}  " + " ".join(f"{int(BOOL[n](s)):>7}" for n in names)
              + f"   {INT['cost'](s):4}  {INT['spread'](s):5}")

    print("\nCLASSIFICATION of all candidates on the full instance")
    for n, c in classify(sols, names).items():
        print(f"  {n:12} {c}")

    print("\nNAVIGATION STEPS on the core facets (solutions after asserting the literal)")
    for n in CORE:
        for b in (True, False):
            print(f"  {lit((n, b)):13} -> {ids(sols, restrict(sols, [(n, b)]))}")

    print("\nFACET-COUNTING WEIGHTS over the core facets: w(l) = |F| - |F after l|")
    F = open_facets(sols, CORE)
    for n in CORE:
        row = []
        for b in (True, False):
            after = open_facets(restrict(sols, [(n, b)]), CORE)
            closed = [m for m in F if m not in after]
            row.append(f"{lit((n, b))}: {len(closed)} (closes {', '.join(closed)})")
        print("  " + "   |   ".join(row))

    print("\nSTORYLINE")
    t1 = [("use_v3", False)]
    S1 = restrict(sols, t1)
    print(f"  Step 1  assert ¬use_v3        -> {ids(sols, S1)}; open now {open_facets(S1, CORE)}")
    print(f"          classification: {classify(S1, CORE)}")
    t2a = t1 + [("same_AD", True)]
    S2a = restrict(sols, t2a)
    print(f"  Step 2a assert same_AD        -> {ids(sols, S2a)}; open now {open_facets(S2a, CORE)}")
    want = ("same_CF", True)
    print(f"          want same_CF: <¬use_v3, same_AD, same_CF> -> {ids(sols, restrict(sols, t2a + [want]))}")
    for keep in ([t2a[0]], [t2a[1]], []):
        print(f"            keep {[lit(l) for l in keep]} + same_CF -> {ids(sols, restrict(sols, keep + [want]))}")
    t2b = t1 + [("same_AD", False)]
    S2b = restrict(sols, t2b)
    print(f"  Step 2b assert ¬same_AD       -> {ids(sols, S2b)}; open now {open_facets(S2b, CORE)}")
    want = ("same_AF", False)
    print(f"          want ¬same_AF: <¬use_v3, ¬same_AD, ¬same_AF> -> {ids(sols, restrict(sols, t2b + [want]))}")
    for keep in ([t2b[0]], [t2b[1]], []):
        print(f"            keep {[lit(l) for l in keep]} + ¬same_AF -> {ids(sols, restrict(sols, keep + [want]))}")

    print("\nINTERVAL FACETS")
    for z, f in INT.items():
        vals = sorted({f(s) for s in sols})
        u, w = vals[0], vals[-1]
        print(f"  {z}: values {vals}, range [{u},{w}], open chain literals "
              f"[{z} <= k] for k in {u}..{w - 1}")
        for k in range(u, w):
            le = [s for s in sols if f(s) <= k]
            print(f"     {z} <= {k}: {ids(sols, le)}   |   {z} >= {k + 1}: "
                  f"{ids(sols, [s for s in sols if f(s) > k])}")

    print("\nNEAR-OPTIMAL BAND (cost <= opt + t): open core facets")
    costs = [INT["cost"](s) for s in sols]
    opt = min(costs)
    for t in sorted({c - opt for c in costs}):  # only attained costs give distinct bands
        B = [s for s in sols if INT["cost"](s) <= opt + t]
        print(f"  cost <= {opt + t:2} ({100 * t // opt:3}% over opt): {len(B):2} solutions, "
              f"open {open_facets(B, CORE)}")

    print("\nCHEAPEST PLAN UNDER EACH LITERAL (lower end of the cost interval)")
    for n in CORE:
        for b in (True, False):
            R = restrict(sols, [(n, b)])
            print(f"  {lit((n, b)):13} cost range [{min(INT['cost'](s) for s in R)}, "
                  f"{max(INT['cost'](s) for s in R)}]")

    print("\nWEIGHTS AFTER ADDING THE STRUCTURAL CANDIDATE alldiff_ACD")
    print("  (same solutions, one more facet: weights are relative to the candidate set)")
    ext = CORE + ["alldiff_ACD"]
    F = open_facets(sols, ext)
    for n in ext:
        w = [len(F) - len(open_facets(restrict(sols, [(n, b)]), ext)) for b in (True, False)]
        print(f"  {n:12} true {w[0]}  false {w[1]}")

    print("\nALGORITHM 1 (ComputeFacets with harvesting), initial solution S1")
    cands = [n for n in names if n != "alldiff_ACD"]
    for policy in ("best", "first"):
        seen = {(n, BOOL[n](sols[0])) for n in cands}
        cls, probes = {}, ["Solve(I) -> S1"]
        while len(cls) < len(cands):
            n = next(m for m in cands if m not in cls)
            if (n, True) in seen and (n, False) in seen:
                cls[n] = "facet"
                continue
            l = (n, not next(b for m, b in seen if m == n))
            W = restrict(sols, [l])
            if not W:
                cls[n] = "forced-true" if not l[1] else "forced-false"
                probes.append(f"Solve(I + {lit(l)}) -> UNSAT  => {n} {cls[n]}")
                continue
            gain = lambda s: len({(m, BOOL[m](s)) for m in cands} - seen)
            w = max(W, key=gain) if policy == "best" else W[0]
            new = sorted(lit(x) for x in {(m, BOOL[m](w)) for m in cands} - seen)
            seen |= {(m, BOOL[m](w)) for m in cands}
            cls[n] = "facet"
            probes.append(f"Solve(I + {lit(l)}) -> S{sols.index(w) + 1}  harvests {', '.join(new)}")
        print(f"  witness policy '{policy}': {len(probes)} solver calls "
              f"(naive: {2 * len(cands)})")
        for p in probes:
            print("     " + p)

    print("\nALGORITHM 3 (IntervalMin on cost), lo = 0, hi = cost of the first solution")
    f = INT["cost"]
    for start in (sols[-1], sols[2]):
        lo, hi = 0, f(start)
        trace = [f"Solve(I) -> S{sols.index(start) + 1} (cost {hi}); lo={lo} hi={hi}"]
        while lo < hi:
            mid = (lo + hi) // 2
            W = [s for s in sols if f(s) <= mid]
            if not W:
                lo = mid + 1
                trace.append(f"Solve(I + cost<={mid}) -> UNSAT; lo={lo}")
            else:
                w = max(W, key=f)  # least helpful witness: closest to the bound
                hi = f(w)
                trace.append(f"Solve(I + cost<={mid}) -> S{sols.index(w) + 1} (cost {hi}); "
                             f"hi={hi}")
        print(f"  {len(trace) - 1} probes, u = {lo}")
        for t in trace:
            print("     " + t)


# Paper notation for the core candidates (math mode).
NOTATION = {
    "use_v3": "\\mathit{use}(v_3)",
    "same_AD": "\\mathrm{A}{\\sim}\\mathrm{D}",
    "same_CF": "\\mathrm{C}{\\sim}\\mathrm{F}",
    "same_AF": "\\mathrm{A}{\\sim}\\mathrm{F}",
    "F_on_v1": "\\mathrm{F}{\\to}v_1",
    "use_v2": "\\mathit{use}(v_2)",
    "same_DF": "\\mathrm{D}{\\sim}\\mathrm{F}",
}


# Forced columns for the table: use(v2) is forced true (v1+v3 hold 10 < 14),
# D~F is forced false (3+6 > 8, the largest capacity).
FORCED = ["use_v2", "same_DF"]


def latex_table(sols, spread=False, forced=False):
    cols = CORE + (FORCED if forced else [])
    print("% Solution table for the running example.")
    print("% Generated by running-example/enumerate.py --latex"
          + (" --forced" if forced else "") + (" --spread" if spread else "") + "; do not edit by hand.")
    print("% Needs \\usepackage{booktabs}; \\checkmark comes with newtxmath (or amssymb).")
    print("\\providecommand{\\yes}{$\\checkmark$}")
    print("\\providecommand{\\no}{$\\cdot$}")
    print("\\providecommand{\\none}{\\textendash}")
    print("\\begin{tabular}{@{}l@{\\quad}c@{\\quad}c@{\\quad}c@{\\qquad}" + "c@{\\enspace}" * (len(cols) - 1) + "c"
          + "@{\\qquad}r" + ("r" if spread else "") + "@{}}")
    print("\\toprule")
    last = 4 + len(cols)
    print(" & \\multicolumn{3}{c}{customers on van} & \\multicolumn{"
          + f"{len(cols)}" + "}{c}{properties} & "
          + ("\\multicolumn{2}{c}{}" if spread else "") + "\\\\")
    print(f"\\cmidrule(r{{1.5em}}){{2-4}}\\cmidrule(r{{1.5em}}){{5-{last}}}")
    print(" & $v_1$ & $v_2$ & $v_3$ & "
          + " & ".join(f"${NOTATION[n]}$" for n in cols)
          + " & cost" + (" & spread" if spread else "") + " \\\\")
    print("\\midrule")
    for i, s in enumerate(sols, 1):
        groups = ["\\,".join(c for c in CUST if s[c] == v) or "\\none" for v in VANS]
        cells = ["\\yes" if BOOL[n](s) else "\\no" for n in cols]
        print(f"$S_{{{i}}}$ & {groups[0]} & {groups[1]} & {groups[2]} & "
              + " & ".join(cells) + f" & {INT['cost'](s)}"
              + (f" & {INT['spread'](s)}" if spread else "") + " \\\\")
    print("\\bottomrule")
    print("\\end{tabular}")


if __name__ == "__main__":
    import sys
    if "--latex" in sys.argv:
        latex_table(solutions(), spread="--spread" in sys.argv, forced="--forced" in sys.argv)
    else:
        main()
