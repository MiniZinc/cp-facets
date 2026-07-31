#!/usr/bin/env python3
"""Table 1 (RQ1) coverage funnel + the locked population reconciliation +
the native/decomposed segmentation artifact that every latency figure reuses.

Run: python3 analysis/table1_coverage.py
Emits into out/: table1_coverage.{tex,csv}, segmentation.csv, and prints the
reconciliation so all downstream denominators are pinned in one place.
"""
import collections
import statistics

import common as C

cov = C.load("coverage")
N = len(cov)
PROB = {r["problem"] for r in cov}

# ---------------------------------------------------------------- funnel
# Each status marks the gate a problem-instance FAILED at; `ok` passes all.
#
# `facet-timelimit` gets its OWN gate, before the facet-yield gate: those runs
# were cut off by the internal 60 s cap having decided nothing, so they are a
# measurement limit and say nothing about whether open facets exist. Folding
# them in with `no-facets` (as an earlier version did) read as "33 instances
# have no open facet", which is wrong — only the 13 `no-facets` ones do, and
# every one of those has a unique solution, so forced-everywhere is the
# CORRECT answer rather than a failure.
GATES = ["Flattened", "Feasible (solution found)", "Candidates found",
         "Classification returned", "Classification completed",
         "$\\geq$1 open facet (navigable)"]
FAIL_GATE = {
    "flatten-failed": 0, "flatten-timeout": 0, "unreadable-fzn": 0,
    "no-solution": 1, "solve-timeout": 1,
    "no-output-vars": 2, "no-candidates": 2,
    "facet-failed": 3, "facet-timeout": 3,
    "facet-timelimit": 4,
    "no-facets": 5,
    "ok": len(GATES),
}
DROP_LABEL = {
    0: "flatten failed/timeout",
    1: "no solution in budget",
    2: "no candidates injected",
    3: "classification crashed/killed",
    4: "cut off at the 60 s cap, nothing decided",
    5: "all candidates forced (unique solution)",
}

status = collections.Counter(r["status"] for r in cov)
unknown = [s for s in status if s not in FAIL_GATE]
assert not unknown, f"unmapped coverage statuses: {unknown}"

rows = [["Attempted", N, "100\\%", ""]]
prev = N
for i, gate in enumerate(GATES):
    passing = sum(1 for r in cov if FAIL_GATE[r["status"]] > i)
    dropped = prev - passing
    reason = f"$-${dropped} {DROP_LABEL[i]}" if dropped else ""
    rows.append([gate, passing, f"{100 * passing / N:.0f}\\%", reason])
    prev = passing

C.write_table(
    "table1_coverage",
    ["Stage", "Instances", "\\% of attempted", "Dropped here"],
    rows,
    caption="Coverage funnel over all 531 problem-instances (178 problems, "
            "up to three instances each). Each stage reports how many survive; "
            "the final row is the navigable set carried into RQ2--RQ4. The last "
            "drop is not a failure: each of those 13 instances has a unique "
            "solution, so every candidate is genuinely forced.",
    label="tab:coverage",
    colspec="lrrl",
)

# ---------------------------------------------------------------- by problem
byp = collections.defaultdict(list)
for r in cov:
    byp[r["problem"]].append(r["status"])
full = sorted(p for p, s in byp.items() if all(x == "ok" for x in s))
part = sorted(p for p, s in byp.items()
              if any(x == "ok" for x in s) and not all(x == "ok" for x in s))
none = sorted(p for p, s in byp.items() if not any(x == "ok" for x in s))

# ---------------------------------------------------------------- segmentation
# A per-problem reference artifact, joining each problem's declared globals
# against Huub's native propagator set. This is the ONE thing in the analysis
# that needs the benchmark suite (it reads each problem's metadata.json), and
# the suite is not shipped. Without BENCHMARKS_DIR the join is skipped and said
# to be skipped — writing a file that reports every problem as having no
# globals would look like data and be wrong.
if C.HAVE_BENCH:
    import csv
    seg_rows = [[p, C.kind_of(p) or "", C.native_class(p),
                 ";".join(C.globals_of(p)), ";".join(C.nonnative_globals(p))]
                for p in sorted(PROB)]
    with open(C.OUT / "segmentation.csv", "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["problem", "kind", "native_class", "globals",
                    "nonnative_globals"])
        w.writerows(seg_rows)

cls_all = collections.Counter(C.native_class(p) for p in PROB)

# native/decomposed over the subset that actually carries latency data: band
# problems (min/max) and navigable problems. Guarded, because a partial run —
# a resumed sweep, or smoke.sh's three-problem pass — legitimately has coverage
# without the later stages, and this table is about coverage.
band_probs = ({r["problem"] for r in C.load("band", "band")}
              if C.exists("band") else set())
nav_probs = ({r["problem"] for r in C.load("scaling", "nav")
              if r["status"] == "ok"} if C.exists("scaling") else set())
def split(probs):
    c = collections.Counter(C.native_class(p) for p in probs)
    nat = c["native"] + c["none"]
    dec = c["decomposed"]
    return nat, dec, c

# ---------------------------------------------------------------- report
print("#" * 68)
print("# TABLE 1  — coverage funnel  (base = %d instances, %d problems)" % (N, len(PROB)))
print("#" * 68)
for r in rows:
    print(f"   {r[0]:34} {str(r[1]):>5} {r[2]:>6}   {r[3]}")
print(f"\n   by problem (base {len(byp)}): "
      f"fully navigable {len(full)}, partly {len(part)}, none {len(none)}")
print(f"   none-navigable problems ({len(none)}): {', '.join(none)}")

# ---------------------------------------------------------------- drop detail
# Every non-`ok` bucket, named, so the funnel's rows can be read without
# going back to the JSONL. The `no-solution` bucket is split by `solve_s`:
# the harness records "huub returned no solution" for BOTH a proved-UNSAT
# model and a 30 s budget miss, and only the elapsed time separates them.
print("\n" + "#" * 68)
print("# WHAT DROPPED OUT, AND WHY")
print("#" * 68)
by_status = collections.defaultdict(list)
for r in cov:
    if r["status"] != "ok":
        by_status[r["status"]].append(r)

SOLVE_BUDGET = 30          # run.py:first_solution
FACET_CAP = 60             # run.py passes `-t 60s` to every facet run
CENSORED = 0.95 * FACET_CAP

ns = by_status.get("no-solution", [])
print(f"   no-solution ({len(ns)}): "
      f"{sum(1 for r in ns if r['solve_s'] >= SOLVE_BUDGET - 1)} hit the "
      f"{SOLVE_BUDGET}s budget, "
      f"{sum(1 for r in ns if r['solve_s'] < SOLVE_BUDGET - 1)} returned early "
      f"(proved UNSAT / exhausted)")
for st in ["solve-timeout", "flatten-failed", "flatten-timeout", "unreadable-fzn",
           "no-output-vars", "no-candidates", "facet-failed", "facet-timeout",
           "facet-timelimit", "no-facets"]:
    rs = by_status.get(st, [])
    if not rs:
        continue
    print(f"   {st} ({len(rs)}):")
    for r in rs:
        extra = ""
        if st.startswith("flatten"):
            extra = f"  flatten {r.get('flatten_s', 0):.0f}s"
        elif st in ("facet-timelimit", "facet-failed", "facet-timeout"):
            extra = (f"  cand {r.get('facetCandidates', r.get('injected', '?'))}"
                     f"  facet_s {r.get('facet_s', 0):.0f}")
        elif st == "no-facets":
            extra = f"  cand {r.get('facetCandidates')}  probes {r.get('facetProbes')}"
        elif st == "no-candidates":
            extra = f"  output vars {r.get('n_output')}"
        print(f"      {r['problem']:30} {r['instance'][:34]:36}{extra}")

# ---------------------------------------------------------------- facet yield
# The other half of RQ1: given that an instance IS navigable, how much of the
# candidate set is actually open? Denominator is `facetCandidates` (what the
# solver saw) rather than `injected` — the FlatZinc reader de-duplicates
# candidates by resolved Boolean view, so the two differ when MiniZinc has
# unified variables.
ok = [r for r in cov if r["status"] == "ok"]
inj = sum(r["injected"] for r in ok)
cand = sum(r["facetCandidates"] for r in ok)
open_ = sum(r["n_facets"] for r in ok)
frac = [r["n_facets"] / r["facetCandidates"] for r in ok]
censored = [r for r in ok if r.get("facetTime", 0) >= CENSORED]

print("\n" + "#" * 68)
print(f"# FACET YIELD on the {len(ok)} navigable instances")
print("#" * 68)
print(f"   injected {inj} -> {cand} candidates after view de-duplication "
      f"({inj - cand} collapsed, on "
      f"{sum(1 for r in ok if r['facetCandidates'] != r['injected'])} instances)")
print(f"   open facets {open_}/{cand} = {100 * open_ / cand:.0f}% of candidates; "
      f"per-instance open fraction median {statistics.median(frac):.2f}, "
      f"mean {statistics.mean(frac):.2f}")
COUNT_BINS = [(2, "1-2"), (5, "3-5"), (10, "6-10"), (20, "11-20"),
              (31, "21-31"), (10 ** 9, "32 (the k cap)")]
cnt = collections.Counter()
for r in ok:
    cnt[next(lbl for hi, lbl in COUNT_BINS if r["n_facets"] <= hi)] += 1
for _, lbl in COUNT_BINS:
    print(f"      open = {lbl:16} {cnt[lbl]:4}  ({100 * cnt[lbl] / len(ok):.0f}%)")
FRAC_BINS = [(0.1, "<10%"), (0.25, "10-25%"), (0.5, "25-50%"),
             (0.9, "50-90%"), (0.999, "90-99%"), (10, "100% (all open)")]
fcnt = collections.Counter()
for x in frac:
    fcnt[next(lbl for hi, lbl in FRAC_BINS if x < hi)] += 1
for _, lbl in FRAC_BINS:
    print(f"      open fraction {lbl:16} {fcnt[lbl]:4}  "
          f"({100 * fcnt[lbl] / len(ok):.0f}%)")
print(f"   CENSORED: {len(censored)} of these {len(ok)} hit the {FACET_CAP}s cap "
      f"with a partial list (facetTime >= {CENSORED:.0f}s), so their counts are "
      f"LOWER BOUNDS")

print("\n" + "#" * 68)
print("# LOCKED POPULATION RECONCILIATION")
print("#" * 68)
print(f"   eligible problems (metadata.json)      : {len(PROB)}")
print(f"   coverage records (= measured instances): {N}")
print(f"   distinct (problem,instance) in coverage: "
      f"{len({(r['problem'], r['instance']) for r in cov})}")
dup = N - len({(r['problem'], r['instance']) for r in cov})
print(f"   duplicate coverage keys                : {dup}")

print("\n" + "#" * 68)
print("# NATIVE / DECOMPOSED SEGMENTATION  (reference only)")
print("#" * 68)
if not C.HAVE_BENCH:
    print("   SKIPPED: needs the MiniZinc benchmark suite for each problem's")
    print("   metadata.json. Set BENCHMARKS_DIR (see config.example.sh) to")
    print("   regenerate segmentation.csv; nothing else in the analysis, and")
    print("   no number in the paper, depends on it — the latency figures")
    print("   segment by solve hardness, not by globals.")
else:
    print(f"   all {len(PROB)} problems : native {cls_all['native']} + "
          f"no-global {cls_all['none']} = {cls_all['native'] + cls_all['none']} "
          f"NATIVE-side  vs  decomposed {cls_all['decomposed']}")
    for name, probs in [("band-stage problems", band_probs),
                        ("navigable (nav-ok)", nav_probs)]:
        nat, dec, c = split(probs)
        print(f"   {name:22} ({len(probs):3}): NATIVE {nat:3} "
              f"(native {c['native']} + none {c['none']})  vs  DECOMPOSED {dec:3}")
    print("\n   segmentation.csv written.")
