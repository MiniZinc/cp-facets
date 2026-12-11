# Faceted Navigation for Constraint Programming

Code, data and the interactive explorer for the paper

> Guido Tack, Sarah A. Gaggl and Johannes K. Fichte.
> *Faceted Navigation for Constraint Programming.*

**Try it in your browser: <https://minizinc.github.io/cp-facets/>**

The facet explorer runs entirely in the browser. MiniZinc and the Huub solver
are compiled to WebAssembly, so nothing is sent to a server. Write a MiniZinc
model, annotate the properties you want to explore with `::facet`, and press
Run; you can then activate and drop facets, see which properties become forced,
compute facet weights, and narrow interval facets.

## What is here

```
huub/              the Huub solver with the facets engine (git submodule,
                   https://github.com/guidotack/huub-facets, tag cpaior27)
experiments/       the evaluation: harness, raw measurements, analysis, and
                   verify_claims.py, which re-checks every number in the paper
running-example/   the paper's running example, checked by brute force and
                   with the solver
CLAIMS.md          every number in the paper, where it comes from, and how to
                   recompute it
INFRASTRUCTURE.md  hardware, software versions and time budgets
```

The facets engine is developed on the `feature/facets` branch of the Huub fork,
<https://github.com/guidotack/huub-facets>, which tracks the current Huub
development version. The submodule here is pinned to the tag `cpaior27`, the
version the experiments were run with. The online explorer is built from the
current `feature/facets` branch, so it may differ in small ways from the
version described in the paper.

## Checking the paper's numbers

This needs only Python 3.9 or newer:

```sh
git clone --recursive https://github.com/MiniZinc/cp-facets.git
cd cp-facets
python3 experiments/verify_claims.py
```

It recomputes every quantitative claim in *Implementation and Evaluation* from
the raw measurements in `experiments/results/`, prints each one with its
denominator, and compares it against the paper. The output ends with

```
23 match, 1 known delta, 0 unexplained, 8 informational
```

`CLAIMS.md` explains each claim, and the one delta (the seeding footnote).
Add `--verbose` to see how each number is derived. The line counts need the
`huub/` submodule; everything else works from the measurements alone.

The running example can be checked the same way:

```sh
python3 running-example/enumerate.py
```

## Building the solver and re-running the experiments

Building the solver needs a Rust toolchain:

```sh
cd huub && cargo build --release
```

`huub/target/release/huub facet model.fzn.json` then starts the interactive
facet explorer on the command line; the Huub documentation in
`huub/docs/src/modelling/facet-exploration.md` describes the annotations and
commands. `running-example/regenerate.sh` reproduces the running example's
solver transcripts.

To re-run the evaluation, you additionally need MiniZinc 2.9.7 and the
[MiniZinc benchmark suite](https://github.com/MiniZinc/minizinc-benchmarks)
(the commit is listed in `INFRASTRUCTURE.md`):

```sh
cd experiments
python3 config.py      # reports what was found, and what is missing
./smoke.sh             # an end-to-end check in about 15 minutes
python3 run.py --help  # the full sweep takes about eleven hours
```

`experiments/config.example.sh` lists the environment variables. The figures
and tables are regenerated with the scripts in `experiments/analysis/`, which
need numpy and matplotlib (`experiments/requirements.txt`).
`experiments/out/FINDINGS.md` is the full report of the evaluation, including
results the paper had no room for.

Absolute paths of the build machine were removed from five of the roughly
12,000 measurement records with `experiments/scrub_paths.py`; all other
records, including timeouts and failures, are exactly as measured.

## The browser explorer

The explorer's sources are in the Huub fork (`playground/` and `web/` on
`feature/facets`), and `playground/README.md` there describes how to build it.
It uses a fork of minizinc-js,
<https://github.com/guidotack/minizinc-js-facets> (branch `facets`), which adds
the functions needed to flatten a model for an external solver and to render
its solutions.

## Use of generative AI

No generative AI tools were used to write the text of the paper. The code and
documentation in this repository and in the forks above were largely generated
with Claude Code, under close human supervision.

## Licence

Mozilla Public License 2.0, the licence of Huub and minizinc-js; see
`LICENSE`.
