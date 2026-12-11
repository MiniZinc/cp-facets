# Computing infrastructure and versions

This repository supports two kinds of reproduction: *re-checking* the
published results from the shipped measurements, and *re-running* the
experiments. They need very different environments.

---

## A. Checking the published numbers

**Python 3.9 or newer.**

`experiments/verify_claims.py` recomputes every quantitative claim in the
paper's *Implementation and Evaluation* from `experiments/results/*.jsonl`
using only the standard library: no solver, no MiniZinc, no benchmark suite and
no third-party packages.

```sh
python3 experiments/verify_claims.py
```

Redrawing the figures and regenerating the tables additionally needs numpy and
matplotlib (`experiments/requirements.txt`). The published artefacts were
produced with:

| component | version |
|---|---|
| Python | 3.14.6 |
| numpy | 2.5.1 |
| matplotlib | 3.11.1 |

`requirements.txt` states lower bounds rather than pins (`numpy>=1.24`,
`matplotlib>=3.7`): nothing in the analysis depends on version-specific
behaviour, and the tables are plain text either way.

---

## B. The published measurement run

Everything the paper reports as a *timing* was measured here.

| | |
|---|---|
| CPU | AMD Ryzen 9 5950X (16 physical cores, 32 threads) |
| RAM | 64 GB |
| OS | Ubuntu Linux |
| parallelism | one job per **physical** core (`TASKSET_CORES=0-31:2`), so that no two timed runs shared an SMT sibling |
| harness concurrency | `run.py --workers 8` |

Core pinning is off by default in the harness (`TASKSET_CORES` empty, no
dependency on Linux `taskset`), which is what makes it runnable elsewhere.
Reproducing the *shape* of the latency distribution does not need pinning;
comparing absolute latencies against the paper does.

### Software

| component | version | note |
|---|---|---|
| Huub | 100.1.0 with the facets engine | the `huub/` submodule, tag `cpaior27` (`f3d8feb`), based on Huub commit `1a5e1d7a` |
| Rust toolchain | 1.97.0 (edition 2024) | `cargo build --release` |
| pindakaas | 0.5.1 | Huub's encoding layer |
| CaDiCaL | as vendored by pindakaas 0.5.1 | the SAT engine behind the LCG solver |
| MiniZinc | **2.9.7** | flattening for the sweep |
| MiniZinc | **2.9.10 or newer** | required for the interactive explorer through the MiniZinc frontend |
| Python | 3.x | the harness itself uses only the standard library |

`Cargo.lock` in the submodule pins every crate exactly, so `cargo build
--release` reproduces the dependency graph. The build needs network access
once, to fetch the crates.

### Benchmark suite

The MiniZinc benchmark model repository, which is public and cited in the
paper, is not included:

```
https://github.com/MiniZinc/minizinc-benchmarks
commit 11e56c8bd62ca227b34a7ba536ca23120d9a0535   (2026-05-13)
```

`experiments/instances.csv` lists exactly which 531 (problem, instance) pairs
were measured and why each was selected, so the selection can be checked
without cloning it. Three problems have an optimisation direction in their
`metadata.json` that disagrees with the model; `experiments/benchmark_errata.py`
corrects it (see `CLAIMS.md`).

### Budgets

Every published number is conditioned on these, and they are unchanged in the
harness (`experiments/run.py`, each annotated with the experiment it belongs
to):

| constant | value | what it bounds |
|---|---|---|
| `SOLUTION_BUDGET` | 30 s | the first solution; decides which instances count as feasible |
| `FACET_CAP` | 60 s | `huub facet -t`, the internal classification cap |
| `FACET_TIMEOUT` | 120 s | wall limit on a one-shot facet run |
| `FLATTEN_TIMEOUT` | 300 s | `minizinc -c` |
| `SOLVE_BUDGET` | 300 s | the band stage's optimisation |
| `WEIGH_BUDGET` | 300 s | weighing (quadratic in the worst case) |
| `NAV_BUDGET` | 600 s | a whole navigation instance: five walks of up to ten steps |

---

## C. The browser explorer

The online explorer, <https://facets.minizinc.org/>, is a static site built by
`.github/workflows/pages.yml` from the `feature/facets` branch of
<https://github.com/guidotack/huub-facets> (`playground/`), with the
`facets` branch of <https://github.com/guidotack/minizinc-js-facets>. It is
built with:

| component | version |
|---|---|
| Emscripten | 6.0.8 for MiniZinc, 6.0.1 for the Huub engine |
| Rust target | `wasm32-unknown-emscripten` |
| libminizinc (compiled to WebAssembly) | commit `32d87096a` (set in the workflow) |
| Node | current LTS (build only) |
| Vite | 6.x, Svelte 5.x |
