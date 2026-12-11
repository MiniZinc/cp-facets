# Every number in the paper, and where it comes from

One command recomputes all of it from the shipped measurements, with no
solver, no MiniZinc, no benchmark suite and no third-party Python packages:

```sh
python3 experiments/verify_claims.py            # add --verbose for derivations
```

It prints each claim with **its denominator** and a verdict, and exits non-zero
only if something is unaccounted for. On the shipped data:

```
23 match, 1 known delta, 0 unexplained, 8 informational
```

`MATCH` means the data reproduces the printed number. `DELTA` means it differs
for a reason stated inline and repeated below. `FAIL` would mean a difference
we cannot account for; there are none.

---

## The claims

Section references are to *Implementation and Evaluation*. "Script" is what
recomputes the number; every figure/table script under `experiments/analysis/`
recomputes the same quantities in more detail and agrees by construction (they
share `analysis/common.py`'s loader).

### Implementation

| # | Paper | Shipped data | Script |
|---|---|---|---|
| 1 | core engine ≈ 1,200 lines | **1,191 code** (2,644 lines incl. comments) | `verify_claims.py --only loc` |
| 2 | CLI ≈ 1,000 lines | **1,021 code** (1,389 lines incl. comments) | as above |

"Code" excludes tests, blank lines and whole-line comments: per file,
everything from the trailing `#[cfg(test)]` module to the end is dropped. The
engine is `facet.rs`, `facet/session.rs` and `facet/weigh.rs`; the CLI is
`huub-cli/src/facet.rs` plus the lines the facet changes add to `cli.rs` and
`lib.rs` (measured against the base commit, so pre-existing CLI code is not
counted).

### Experimental setup

| # | Paper | Shipped data | Script |
|---|---|---|---|
| 3 | 178 problem models | **178** | `verify_claims.py --only setup` |
| 4 | up to three instances per model → 531 instances | **531** | `census.py`, `instances.csv` |
| 5 | feasible solution for 423 | **423** | `verify_claims.py`, `analysis/table1_coverage.py` |
| 6 | time budget of 30 s | **30 s** | `run.py:SOLUTION_BUDGET` |
| 7 | 11,159 properties injected | **11,159** | `verify_claims.py --only setup` |
| 8 | min 3 / max 32 properties | **3 / 32** | `verify_claims.py --only setup` |

The selection policy is the smallest, median and largest data file per
problem, up to 5 MB. Five problems contribute fewer than three instances
because they curate fewer, and 2 over-cap instances were forced back in so
that all 178 problems are represented. `instances.csv` lists every measured
pair with its size and the reason it was chosen.

### Performance evaluation — classification

| # | Paper | Shipped data | Script |
|---|---|---|---|
| 9 | 419 (99 %) classify ≥ 1 property | **419/423 (99 %)** | `verify_claims.py --only classification` |
| 10 | 399 (94 %) fully classified | **399/423 (94 %)** | as above |
| 11 | 10,290 (92 %) properties are facets | **10,290/11,159 (92 %)** | as above |
| 12 | 308 (73 %) instances ≥ 90 % facets | **308/423 (73 %)** | as above |

### Performance evaluation — navigation (the central claim)

| # | Paper | Shipped data | Script |
|---|---|---|---|
| 13 | five explorations of up to ten facets | **5 walks × depth 10** | `verify_claims.py --only navigation` |
| 14 | 15,399 exploration steps | **15,399** | as above; `analysis/fig3_nav.py` |
| 15 | 44 % under 100 ms | **6,736/15,399 (44 %)** | as above |
| 16 | 72 % under one second | **11,040/15,399 (72 %)** | as above |
| 17 | 93 % within ten seconds | **14,341/15,399 (93 %)** | as above |
| 18 | footnote: Mersenne Twister seeded with 0 | **walks are seeded per instance** — see delta A | `run.py:do_nav` |

Median step latency is 163 ms. 135 steps (0.9 %) were cut off by the session
deadline and are lower bounds, not measurements; they are kept in the
distribution rather than dropped, which makes the bands slightly pessimistic.

### Performance evaluation — interval facets

| # | Paper | Shipped data | Script |
|---|---|---|---|
| 19 | median 10 % overhead vs branch-and-bound | **median 1.10× over 63 instances** | `verify_claims.py --only intervals`, `analysis/fig4_chains.py` |
| 20 | same optimum on all 156 | **156 of 156** | `analysis/e4_native_compare.py` |

On claim 19, note the population: the ratio is over chains that resolved to an
*untruncated* range on instances whose optimum branch-and-bound proved. Chains
that hit the 512-rung materialisation cap stop early and so look cheap;
including them would give a misleading median of 0.82×. `fig4_chains.py`
excludes them and so does `verify_claims.py`.

The shipped engine resolves interval bounds by assuming order-encoding literals
on demand rather than materialising one rung per domain value. On that engine
the overhead is **1.00×** over 130 instances, and objectives with two billion
values become chainable at all — but that is a later engine than the sweep the
paper quotes, so the published number stands on the rung-encoded run.

On claim 20, one problem's optimisation direction is corrected on load; see
[Benchmark metadata errata](#benchmark-metadata-errata) below.

### Performance evaluation — weighing

| # | Paper | Shipped data | Script |
|---|---|---|---|
| 21 | 93 fully facet-navigable problems | **93 weighed** — see note | `verify_claims.py --only weighing` |
| 22 | k ∈ {8, 16, 32, 64} | **{8, 16, 32, 64}** | `run.py:WEIGH_K` |
| 23 | 300-second time budget | **300 s** | `run.py:WEIGH_BUDGET` |
| 24 | median ≈ 2 satisfiability checks per facet | **2.00 over 956 runs** | `verify_claims.py --only weighing` |

On claim 21: recomputing "problems all of whose instances are navigable" from
the shipped coverage data gives 94. `concert-hall-cap` became fully navigable
after an `int_value_precede` fix, when coverage was re-run — later than the
weighing stage, which had already selected its 93. `verify_claims.py` reports
both.

Claim 24 is about Algorithm 2, the co-occurrence weigher, which is what the
solver runs. The per-facet recomputation it replaced needs **14.25** checks per
facet on the same instances.

---

## Known delta

**A — the seeding footnote.** The paper attaches "Python's Mersenne Twister
seeded with the constant 0" to the exploration steps. The constant-0 seed is
the one used for *property injection* (`random.Random(0)` in
`inject.py:inject_bool_facets`). The exploration walks are seeded separately,
per instance, from the instance name (`random.Random(f"{problem}/{data.stem}")`
in `run.py:do_nav`), so a re-run repeats the same walks. Both are
deterministic. Probe counts, facet sets and weights reproduce exactly;
wall-clock latencies reproduce in distribution.

---

## Benchmark metadata errata

The harness reads each problem's optimisation direction from the benchmark
suite's `metadata.json`. For three problems that disagrees with the model:

| Problem | `metadata.json` | Model's `solve` item |
|---|---|---|
| `roster-sickness` | `min` | `maximize objective` |
| `cyclic-rcpsp` | `sat` | `minimize` |
| `sugiyama` | `sat` | `minimize` |

Branch-and-bound and interval-facet resolution take the direction from the
flattened model, so the measurements are correct. Only the harness's
interpretation of them was affected, for `roster-sickness`:

- **Interval facets (claim 20).** The comparison uses the lower end of the
  interval for minimisation and the upper end for maximisation. Treated as
  minimisation, `roster-sickness/large-2-2` compared its lower end (188,347)
  against the optimum (191,062) and counted as a miss. Its upper end is
  191,062, so the interval facets match the optimum on all 156 instances.
- **Near-optimal band study** (`experiments/out/FINDINGS.md`, RQ7; not in the
  paper). The bound was widened in the wrong direction, so the 12
  `roster-sickness` band records with a non-zero tolerance came back
  infeasible. None of them entered a completed curve, so the band figures and
  tables are unchanged.

`experiments/benchmark_errata.py` corrects the direction when results are
loaded. The raw `results/*.jsonl` are left exactly as measured: a corrected
record keeps the original value in `kind_recorded`, and the affected band
records get `status = "wrong-direction"`. `run.py` applies the same correction
for re-runs. `cyclic-rcpsp` and `sugiyama` are deliberately not corrected:
labelled `sat`, they were excluded from the optimisation experiments, and
correcting them would change the population a re-run measures.

---

## Corrections since an earlier version of the paper

Building this repository turned up several numbers that an earlier version of
the paper got wrong. The paper now prints the measured values; nothing changed
a conclusion.

- **Instances:** 531 measured, not the nominal 178 × 3 = 534.
- **First-solution budget:** 30 s. The earlier 60 s was `FACET_CAP`, the
  internal cap on facet classification.
- **Properties and facets:** 11,159 and 10,290 rather than 11,134 and 10,265,
  and 308 rather than 307 instances with ≥ 90 % facets. The earlier snapshot
  had one navigable instance fewer (`accap/accap_a3_f20_t10`, 25 properties,
  all facets). All percentages are unchanged.
- **Interval facets:** "155 of 156, timed out on one instance" became "all
  156" — see the errata above. No instance timed out.
- **Lines of code:** ≈1,200 and ≈1,000 rather than ≈1,500 and ≈1,800, counted
  as described under *Implementation*.

---

## Beyond the paper

`experiments/out/FINDINGS.md` is the full internal report of the evaluation,
including results the paper had no room for (the accelerator ablation, the
near-optimal band study, structural facets defined by global constraints) and
its own self-criticism — for instance that phase-biased weighing, which a pilot
measured at 2.15×, is worth only 1.16× at scale. The figures and tables it
refers to are all in `experiments/out/`, regenerable with
`analysis/*.py`.
