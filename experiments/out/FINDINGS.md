# Facet evaluation — findings

Results of the facet evaluation sweep, over the full MiniZinc benchmark suite.
The harness that produced every number here is `run.py`; the scripts that derive
them are `analysis/*.py`. Every claim the paper makes is re-checked independently
by `verify_claims.py`.

**How to read this.** Every number here is regenerated from
`results/*.jsonl` by `analysis/*.py` — nothing is hand-copied, and each
script prints its own denominators. To rebuild everything:

```
cd experiments/facet-eval/analysis && for s in table1_coverage fig1_2_scaling \
  fig3_nav fig4_chains e4_native_compare fig5_6_band table3_weighing \
  fig7_table7_structural; do ../.venv/bin/python $s.py; done
```

**Interactivity bands** (fixed before the sweep, never retrofitted):
`<100 ms` instant, `<1 s` interactive, `<10 s` tolerable, `≥10 s` not.

---

## Summary

| RQ | Question | Answer |
|---|---|---|
| RQ1 | Where is facet navigation possible at all? | **73%** of instances (386/531). Every drop is a solver or modelling limit, none is facet-specific. Where it works, **92%** of candidates are open facets. |
| RQ2 | Is initial classification interactive, and how does it scale in \|L\|? | Yes. Probes grow **sublinearly** in the candidate count; time tracks instance hardness, not model size. |
| RQ3 | **Is a navigation step interactive?** (the central claim) | **Yes: 72% of 15 399 steps `<1 s`, 93% `<10 s`**, median 163 ms — and latency falls monotonically with stack depth, 233→113 ms. |
| RQ4 | Do integer facets pay off, and are they correct at scale? | Correct: **156/156** against the branch-and-bound optimum. After the native-chain rewrite, cost is logarithmic even on two-billion-value domains. |
| RQ5 | Where does weighing become impractical? | **No longer at the reference size.** The co-occurrence weigher cuts weighing 5.6×→10.7× in probes over the per-facet recomputation, growing with k: at k=32 it is **1.35 s** against 15 s, and 95% of k=64 runs now finish in budget against 79%. |
| RQ6 | Do the accelerators earn their keep? | Unevenly. Bundling is worth **2.7×** on classification and the weighing *method* **5.7×**, but phase biasing within the old weigher only **1.16×**, not the pilot's 2.15×. 731 instances agree exactly across settings, **0 disagreements**. |
| RQ7 | Can a user explore around the optimum of a problem too hard to solve? | **Yes — this is the pitch.** Freedom-vs-tolerance is 100% monotone on completed curves; band classification is sub-second on instances the solver can handle. |
| RQ8 | Can facets be defined by global constraints? | Yes, soundly (both polarities verified behaviourally, 0 silently wrong) and affordably when the definition is **scoped to a subset**. |

**The one thing that explains every negative result:** cost is dominated by
per-probe *assumption-solve* cost, i.e. by how hard the instance is for the
solver — not by anything the facet machinery does. See
[the load-bearing decision](#the-load-bearing-analysis-decision) below.

---

## RQ1 — coverage: where facets work at all

### Populations

178 eligible problems (those with a `metadata.json`) → **531 measured
problem-instances**: up to three per problem (smallest / median / largest data
file, ≤5 MB), 529 by that policy plus 2 forced over-cap instances so that all
178 problems are represented. 0 duplicate keys. (`census.py`.)

### The funnel (Table 1)

| stage | instances | dropped here |
|---|---|---|
| attempted | 531 | |
| flattened | 525 (99%) | −6 flatten failed or timed out |
| feasible (a solution was found) | 423 (80%) | −102 no solution in budget |
| candidates injected | 420 (79%) | −3 no injectable output variable |
| classification returned | 419 (79%) | −1 killed at the 120 s wall |
| classification **completed** | 399 (75%) | −20 cut off at the 60 s cap, nothing decided |
| **≥1 open facet (navigable)** | **386 (73%)** | −13 all candidates forced — *the correct answer* |

By problem: 94 of 178 fully navigable (all instances), 66 partly, 18 none.

Every row of this funnel is named, instance by instance, by
`analysis/table1_coverage.py` (section *WHAT DROPPED OUT, AND WHY*). The
substance:

**−6 flatten (2 errors, 4 timeouts at the 300 s cap).** Two are
`search_stress2/{05_06, 07_02}`: an assertion inside the *benchmark model*
(`eq2`'s `assert(dom(x) == 0..n)`) fires once the flattener has tightened the
domain via the preceding gadget's `x != 0`. It fails identically under the
stock `-Gstd` library, so it is a model bug, not a Huub one. Of the timeouts,
`gt-sort` ×2 is a `var set of int` decomposition blow-up (Huub's library
includes `nosets.mzn`; the *smallest* instance does flatten, in 83 s, to 64 764
variables) and `monitor-placement-1id` / `rcpsp_max` are simply the largest
instances of their families (the same problems' median instances flatten in
271 s and 0.2 s).

**−102 feasibility — the dominant drop, and not facet-related.** 98 runs
returned no solution within the injector's 30 s budget (of which **80** hit
that budget and **18** returned early having proved UNSAT or exhausted the
space — `solve_s` is the only thing separating the two, so the harness's
`no-solution` label conflates them), plus 4 killed at the subprocess wall.
Facet exploration needs a feasible point; this row measures Huub's solving
speed, not the feature.

**−3 no candidates.** All three are `work-task-variation`, whose flattened
`output` section contains exactly one name — `cost`, a bare `var int` with no
declared bounds. The injector only names output-section variables (that is what
makes labels readable, `course_period[7]=6`) and needs finite bounds to choose
a value keeping both polarities reachable. Its real decision variables are
never marked for output. A limitation of *mechanical injection* plus a
modelling style, not of the solver: a hand-written `::facet` works fine here.

**−1 classification returned nothing.** `arithmetic-target/8657_…` was killed
at the harness's 120 s wall. (This row was −2 before the `int_value_precede`
underflow was fixed; `concert-hall-cap` now classifies all 25 candidates as
facets in 2 probes.)

**−20 cut off, nothing decided.** These hit the internal 60 s classification
cap (`-t 60s`) with every candidate still `Undetermined`. They are a
measurement limit and say nothing about whether open facets exist — which is
why they now get their own funnel row instead of being pooled with the row
below. (An earlier version of Table 1 pooled them, and so read as "33 instances
have no open facet", which is wrong.)

**−13 all candidates forced — a correct answer, not a failure.** Verified by
exhaustive enumeration: **every one of these 13 instances has exactly one
solution** (`huub -a` completed with a single solution in ≤30 s for each).
When the model admits one solution, every candidate is true in every solution,
so "no open facet" is the right verdict. They are puzzle-style models: `amaze`
×3, `amaze3`, `nonogram` ×3, `sudoku_fixed`, `hitori`, `nmseq`,
`parity-learning`, `multi-knapsack`, `multi-knapsack-global`.

Note that solution-guided injection is the best possible on this axis: it makes
each candidate true in at least one solution by construction, so a candidate
can only come out closed by holding in *all* of them.

### Facet yield on the 385 navigable instances

11 554 candidates injected → **11 134 candidates** as the solver saw them (420
collapse on 72 instances, because the FlatZinc reader de-duplicates candidates
by resolved Boolean view when MiniZinc has unified the underlying variables) →
**10 265 open = 92% of candidates**. Per-instance open fraction: median 1.00,
mean 0.92.

| open facets per instance | instances | | fraction of candidates open | instances |
|---|---|---|---|---|
| 32 (the `k` cap) | 185 (48%) | | 100% | 253 (66%) |
| 21–31 | 123 (32%) | | 90–99% | 54 (14%) |
| 11–20 | 48 (12%) | | 50–90% | 62 (16%) |
| 6–10 | 20 (5%) | | 25–50% | 11 (3%) |
| 3–5 | 6 (2%) | | 10–25% | 2 (1%) |
| 1–2 | 3 (1%) | | <10% | 3 (1%) |

So "navigable" is not a technicality: **361/385 (94%) have ≥10 open facets and
315 (82%) have ≥20**; only three instances have ≤2 (`evm-super-compilation` 1,
`gt-sort/n7` 1, `roster-sickness/large-2-2` 2).

**Classification is exact where it completes.** Each verdict (`Facet` /
`ForcedTrue` / `ForcedFalse`) is a completed SAT/UNSAT probe under assumptions,
not an estimate; only an interrupted probe yields `Undetermined`, and that is
reported rather than guessed. So of the 531: **369 fully classified**, 16
partially (below), 20 not at all, 2 failed.

---

## Data-quality caveats that shape the numbers

### `-t 60s` censoring — affects coverage *and* band

The internal cap silently truncates a classification and drops the undecided
candidates from the printed list, so a partial run looks like a complete one:

- **coverage:** 16 of the 385 navigable instances have `facetTime ≥ 57 s`;
  their facet counts are **lower bounds**. `do_coverage` only flags
  `facet-timelimit` when the resulting list is *empty*.
- **band:** 32% of `band` records hit the cap yet were labelled `status=ok`
  with a partial or empty count. Those spurious zeros were the *entire* source
  of the apparent 15% non-monotone freedom curves; the freedom analysis
  therefore uses only completed classifications (`facetTime < 57 s`), while the
  latency analysis keeps the censored points pinned at the cap.

Worth a one-line paper caveat and a harness fix (both stages should flag the
cap the way `do_coverage` does for empty lists). Related: the cap is not hard —
three coverage runs overran it (62.9 s, 70.7 s, 117.4 s), so the terminate
check is not polled inside every probe.

### What an RQ3 step actually is

E3 is its own harness stage (`run.py --stages nav`). Every instance of the
locked 531 is attempted; the ones that yield steps are the **387** that reach a
non-empty facet set. Each is walked **five times to depth ten**, and each step
asserts a facet drawn uniformly from those open *at that point*, to a polarity
drawn uniformly too, seeded per instance. The walks share one session — between
walks the stack is `reset`, which is a cache pop and costs no solving — and the
harness drives the REPL interactively, because a pre-written script cannot know
which facets are still open after an assertion.

**15 399 steps, and this time none of them are phantoms.** The predecessor of
this stage asserted candidate indices 0–4 blind; a rejected assert still
printed a `facetStep` block carrying the *previous* step's numbers, which
inflated the count by 21%. Both halves of that are now closed — the CLI reports
a step only when the assert succeeded, and the walk only ever asserts a facet
it just saw to be open — and the data confirms it: `fig3_nav.py`'s recovery
filter finds **0** duplicate blocks in the new run, against 342 in the old one.

Two budget subtleties, both discovered by this run and both worth a sentence in
the paper's methodology:

- **`-t` is a session deadline, not a per-operation one.** It is set once when
  the session starts, so the initial classification and all 50 steps draw on
  it. At the `-t 60s` used by the one-shot stages the session died mid-walk and
  every subsequent `list` returned empty, which is indistinguishable from "the
  facet set collapsed" — instances whose classification took 35–60 s produced
  exactly one step per walk. The nav session now gets the whole 600 s instance
  budget.
- **A step interrupted by that deadline is a lower bound**, not a measurement,
  and is flagged `censored` per step; the depth table excludes them. In the
  final run 111 of 15 399 steps (0.7%) are censored, and 13 instances had their
  initial classification hit the cap.

### Wrong optimisation direction in the suite's metadata

The harness takes each problem's direction (`kind`) from the suite's
`metadata.json`. For `roster-sickness` that says `min`, but the model says
`maximize objective` (`cyclic-rcpsp` and `sugiyama` are labelled `sat` but
minimise, which only kept them out of the optimisation stages). Solving and
chain resolution take the direction from the flattened model and are correct;
the harness's reading of their results was not:

- **RQ4 oracle:** the lower end of the `roster-sickness/large-2-2` chain was
  compared against the maximum and counted as the single miss. It is a match.
- **RQ7 band:** the band's sense came from the model (`>=`) but its bound from
  the metadata (optimum × (1 + tol)), so the 12 `roster-sickness` band records
  with tol > 0 asked for more than the optimum and came back infeasible. They
  never entered a completed freedom curve, so Fig 5/6 and Table 6 are
  unchanged.

`benchmark_errata.py` corrects the direction when results are loaded: `kind`
is replaced (the recorded value is kept in `kind_recorded`), and the affected
band records get `status = "wrong-direction"`. The raw `results/*.jsonl`
are left as measured. `run.py` now applies the same correction, and takes the
band's direction from the flattened model.

### The load-bearing analysis decision

The pre-registered plan said to segment latency by native-vs-decomposed
globals. **Tested against the full sweep, that split does not hold** — it is
only a weak predictor (band `<1 s`: 45% native-side vs 33% decomposed; nav
steps 80/72/65%). `circuit`/`subcircuit`/`network_flow_cost` problems run
`<1 s`; a dozen no-global models hit the cap.

The real driver is **solve hardness**. Probe *counts* are small and bounded
(median 7, max 64 — the O(log) claim holds), so all latency variance is
per-probe assumption-solve cost (median 0.37 s/probe, p90 = the 60 s cap).
Segmenting by whether the optimisation proved optimal or stayed budget-bound
splits it cleanly: **proved → median 0.55 s, 57% `<1 s`; budget-bound → median
60 s, 15% `<1 s`.**

Decision (2026-07-24): **all latency figures segment by solve-hardness; the
globals angle is dropped.** Story, unchanged but better grounded: *interactive
wherever the solver can handle the instance; the slow tail is a solver-hardness
limit, not a facet-cost limit.* (`segmentation.csv` keeps the globals join for
reference.)

---

## Per-RQ findings

- **RQ2 classification vs |L| — holds, as hypothesised.** Probes grow
  *sublinearly* in k (2→18 as k goes 8→256: a 9× rise for 32× the candidates;
  probes-per-candidate falls 0.25→0.07). Time is per-probe-driven and tracks
  hardness, not instance size. (Fig 1, Fig 2.)
- **RQ3 navigation step — holds; this is the headline.** **15 399 steps over
  387 instances: 72% `<1 s`, 93% `<10 s`**, 44% under 100 ms, median 163 ms.
  Latency falls **monotonically** across all ten depths — median 233 ms at the
  first assert to 113 ms at the tenth — exactly as monotonicity predicts, and a
  claim the old depth-5 sample could not support. Split by hardness (coverage
  `solve_s`): easy (≤1 s) 78% `<1 s` / 95% `<10 s`, median 108 ms; hard 27% /
  76%, median 3.0 s. (Fig 3, Table 4; population and budget caveats
  [below](#what-an-rq3-step-actually-is).)
- **RQ4 integer chains — refines the pilot.** Oracle correct 79/79 on the rung
  encoding; probes 0.79× the binary-search bound. The pilot's "33× slower than
  branch-and-bound" does **not** generalise: where a chain resolves and B&B
  proves, cost is median **1.1×** (0.3–3.1× p10–p90). Under the rung encoding
  the real limit was coverage — only 18% of chains resolved, 66% were
  domain-capped (>512 rungs) — which the follow-up below removes. (Fig 4,
  Table 2.)
- **RQ5 weighing — the negative result is now largely repaired.** E5 was re-run
  as an A/B of the two weighers on the *same* injected instances over the 93
  fully-navigable problems (Table 3). The per-facet recomputation reproduces
  the originally published cost — 86→228→614 probes and 0.85→3.3→15.0 s as k
  goes 8→16→32 — while the co-occurrence weigher needs **15→30→65 probes and
  0.18→0.42→1.35 s**, a speedup that *grows* with k (5.6×→8.4× in probes,
  3.8×→7.0× in time) exactly as sharing predicts. At the new k=64 rung it is
  10.7×/9.1×, and the fraction finishing inside the 300 s budget rises from
  79% to **95%**. Classification cost is unchanged (71 vs 72 ms at k=8), the
  control that confirms only the weigher moved. Weighing at the reference size
  is now a second-scale operation rather than a fifteen-second one.
- **RQ6 accelerators — two earn their keep, one barely.** Over the 93
  fully-navigable problems (Table 5): initial classification costs a median
  **2 probes / 89 ms** bundled against **16 / 252 ms** per-candidate — a
  **2.7×** saving — with phase-biased per-candidate in between (10 / 196 ms).
  The weighing *method* is worth **5.7× probes / 4.0× time** at k=8
  (co-occurrence 15 / 222 ms vs recompute 86 / 1054 ms). The weighing
  *strategy* is the disappointment: within the recompute path, phase biasing
  buys only **1.16×** (86 vs 113 probes), not the 2.15× the pilot reported on
  one fixture — and it is unsound, see the note below. Each run's result line
  is recorded, so the stage doubles as a correctness check: **731 comparable
  instances across the three phases, 0 disagreements.**
- **RQ7 near-optimal band — holds, and is the pitch.** Freedom is **100%
  monotone** in tolerance among completed curves (216/216; median open fraction
  0.56→0.93 over 0→25%). Band classification is sub-second and gets *cheaper*
  as the band widens on proved instances; budget-bound instances sit at the cap.
  (Fig 5, Fig 6, Table 6.)
- **RQ8 structural facets — holds; sound, affordable, hardness-limited.**
  Across 4 models (rcpsp, openshop, accap, on-call), globals reified over
  subsets give **sound facets** (Table 7: 12 open and two-sided, 4 forced — all
  legitimate answers, 0 silently wrong; all six patterns P1–P6). Classification
  is `<1 s` on the large majority; the hard packing instance accap
  `a3_f20_t10` inherits solve cost (29.9 s) — the same solve-hardness limit
  seen throughout. The +5% band mostly tames the all-variable blow-up §3.3 saw
  unbanded: rcpsp/09 (120 tasks) classifies the all-variable scope in 0.03 s
  banded against a 40 s timeout unbanded (1.1 s for its full six-candidate
  set). The scope knee survives where the instance is hard — accap
  `a4_f30_t15` goes 1.0 s (subset) → 45.7 s (all). Subset-scoped
  native-global facets are cheapest. (Fig 7, Table 7.)

---

## Follow-up: native (on-demand) chains — RQ4's limit removed

The rung materialisation that limited RQ4 was replaced with **LCG-native
chains**: `resolve_chain` now assumes the order-encoding literal `q <= t` on
demand (the solver's own bounding mechanism) instead of pre-building one reified
rung per domain value. Re-running the chain stage with the rebuilt engine
(`analysis/e4_native_compare.py` → `table2b_chains_native`; rung baseline
`results/chain.jsonl`, native `results/chain_native.jsonl`):

- **Wide domains now work at all.** 79 chains whose objective domain exceeds
  512 values — up to **2 014 326 921** values — resolve; the rung encoding could
  not even build them (a `var 0..1e6 ::facet` now flattens to 328 bytes instead
  of a million reified constraints).
- **It also fixed a silent correctness bug.** All 44 endpoint disagreements
  between native and the rung baseline were *capped* baseline chains that had
  truncated their range at the 512-rung cap; native matched the proven optimum
  on all 43 of those with a proof. Overall oracle **156/156 (100%)** exact
  against the B&B optimum. (An earlier version of this report said 155/156:
  the benchmark suite's `metadata.json` lists `roster-sickness` as a
  minimisation problem, but its model maximises, so the oracle compared the
  chain's lower end against a maximum. The chain's upper end, 191 062, is the
  proved optimum. `benchmark_errata.py` corrects the direction on load.)
- **Cost is logarithmic at any scale.** Even a two-billion-value domain
  resolves in ≤56 probes (median 13; 0.79× the binary-search bound).
- **Residual limit is solve hardness, not materialisation.** Raw resolution
  rises only modestly, 149/435 → 159/433 — but only 79 of the baseline's 149
  were *sound* (the rest had truncated their range at the cap), so trustworthy
  resolutions double. The chains that still time out are limited by per-probe
  assumption-solve cost, the same ceiling as every other RQ. The facet
  machinery is no longer the bottleneck.

Engine change implemented and fully verified (nextest, doctests, clippy, fmt,
mdbook all green). It is the engine shipped in `facets.patch`.

---

## Deliverables and open items

`out/` holds each figure as PDF+PNG and each table as booktabs `.tex` + `.csv`
— **all complete**: Table 1 (coverage), Fig 1/2 (RQ2), Fig 3 + Table 4 (RQ3),
Fig 4 + Table 2 + Table 2b (RQ4), Fig 5/6 + Table 6 (RQ7), Table 3 + figR
(RQ5), **Table 5 (RQ6)**, Fig 7 + Table 7 (RQ8). Raw data for the targeted runs
is in `results/{weigh,structural,nav,ablate}.jsonl`. Nothing committed to git — user's call.

Known issues:

1. **Fixed and re-run.** `int_value_precede` aborted the solver on
   `concert-hall-cap` (reproducible without facets under `huub -a`). The
   bounds propagator asked to repair the upper bound of value 0, whose window
   is empty by construction — `last[0]` is a permanent sentinel — so the loop
   never ran and the boundary case indexed `vars[-1]`. `propagate` now skips
   value 0, as the value-consistent propagator already did, and both boundary
   cases guard the empty window. Verified: the instance classifies all 25
   candidates in 2 probes, and on the 36 instances of the 12 benchmarks using
   `*precede_chain` the pre- and post-fix binaries agree everywhere (the two
   apparent differences against the recorded sweep are a 30 s solve-budget
   boundary and a censored count, both reproduced identically by *both*
   binaries on the same machine).
2. **Open.** The facet time limit overruns its budget — three coverage
   instances by up to 2×, and two nav instances by enough to trip a read
   timeout 60 s past the session deadline. The terminate callback is evidently
   not polled inside every probe.
3. **Fixed and re-run.** A rejected `assert` emitted a
   `facetStep` block carrying the *previous* step's numbers, inflating the RQ3
   step count by 21%; `dispatch_assert` now reports a step only on success
   (same for a rejected `weights`). `fig3_nav.py` keeps the recovery filter for
   the existing data.
4. **Fixed and re-run.** E3 is now its own harness stage
   (`run.py --stages nav`) doing what plan §5 specifies: five independent walks
   of up to ten asserts per instance, each step's facet drawn uniformly from
   those open at that point (polarity too), seeded per instance, driving the
   REPL interactively. It also covers instances the k-sweep's k=32 rung never
   reached, and records each step's session step counter so a duplicate block
   is visible in the data rather than inferred.
5. **Fixed and re-run.** Every stage now flags `censored` when
   a classification hit the internal cap, whatever it returned — not only when
   the facet list came back empty.
6. **Fixed and re-run.** `no-solution` now splits into `unsat`
   (the model has none) and `no-solution`/`solve-timeout` (the budget ran out).
7. **Done.** `huub facet --strategy/--step-strategy/
   --weigh-strategy` exposes the accelerator choice, and `run.py --stages
   ablate` measures it — RQ6/Table 5, the one experiment the plan never ran,
   now produced over the 93 fully-navigable problems.
8. **Done — implemented and measured.** Weighing's `O(|F|²)` cost was
   attackable: weight is a pairwise property of the solution space, and every
   satisfying probe already returns a complete assignment that settles a
   quadratic number of pairs at once, but the witness is projected to one bit
   per candidate and discarded between recomputations. Shipped as
   `WeighMethod::CoOccurrence` and measured in the RQ5 A/B above; the method is
   documented in `crates/huub/src/facet/weigh.rs`.
9. **Open, and newly found.** The per-facet recompute weigher
   (`weigh_facet_probed_with`) reports an inflated weight on a small number of
   instances, and *which* ones depends on the strategy — proof in itself, since
   a strategy may only change probe counts. On `elitserien/handball9` at k=32,
   two facets are weighed `2/1` under `--weigh-strategy phased`, one of them
   `1/1` under `per-candidate`, and both `1/1` under `bundled`; the
   co-occurrence weigher and an independent assert-then-relist check both give
   `1/1`, so the recompute path is the wrong one. Not budget-related: identical
   under a 300 s and a 3000 s limit with the weigh taking 30 s. It affects
   2 of 961 paired runs (three facets) and no published number, since the old
   Table 3 quoted timings rather than weights — but the same `recompute_with`
   machinery backs navigation steps, so it deserves a root-cause hunt.
