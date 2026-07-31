# Configuration for the facet evaluation harness.
#
#   cp config.example.sh config.sh    # edit, then:
#   source config.sh
#
# NOTHING HERE IS NEEDED TO ANALYSE THE SHIPPED DATA. Every figure, every table
# and `verify_claims.py` run against `results/` out of the box:
#
#   python3 -m venv .venv && .venv/bin/pip install -r requirements.txt
#   python3 verify_claims.py                     # no dependencies at all
#   cd analysis && ../.venv/bin/python table1_coverage.py
#
# The variables below are for RE-RUNNING the sweep (`run.py`, `e8_structural.py`),
# which needs a built solver, a MiniZinc install and the benchmark suite.
# `python3 config.py` prints what is resolved and whether each path is usable.

# ---------------------------------------------------------------- data
# Where measurements are read from and written to. Defaults to the shipped
# `results/` beside this file — point it somewhere else to keep a re-run's
# output separate from the published data (which is what smoke.sh does).
# export RESULTS_DIR="$PWD/results"

# Flatten cache, shared by every stage. Pure scratch: delete it freely, it is
# rebuilt on demand. Expect a few GB over a full sweep.
# export FZN_CACHE="$PWD/fzn"

# ---------------------------------------------------------------- tools
# The huub binary built from the patched tree (`cargo build --release`), and
# the solver's MiniZinc library. Both default to the Huub checkout this
# directory sits in or beside, so they usually need no setting.
# export HUUB_BIN="/path/to/huub/target/release/huub"
# export HUUB_MZN_LIB="/path/to/huub/share/minizinc/huub"

# The minizinc executable. Defaults to whatever is on PATH. A MiniZincIDE
# bundle keeps it out of PATH, so point at it explicitly:
#   Linux bundle : export MINIZINC_BIN=".../MiniZincIDE-2.9.7-bundle-linux-x86_64/bin/minizinc"
#   macOS app    : export MINIZINC_BIN="/Applications/MiniZincIDE.app/Contents/Resources/minizinc"
# The published sweep used 2.9.7; the interactive REPL needs >= 2.9.8.
# export MINIZINC_BIN="minizinc"

# The MiniZinc benchmark suite's `problems/` directory:
#   git clone https://github.com/MiniZinc/minizinc-benchmarks
# There is no default — the suite is large and public, so it is cited and
# pinned (see INFRASTRUCTURE.md) rather than shipped. `instances.csv` records
# exactly which (problem, instance) pairs were measured, so the selection is
# checkable without it.
# export BENCHMARKS_DIR="/path/to/minizinc-benchmarks/problems"

# ---------------------------------------------------------------- cpu pinning
# Cores to pin timed runs to, one job per core. EMPTY (the default) means no
# pinning at all and no dependency on Linux `taskset`.
#
# The published timings used one job per PHYSICAL core of an AMD Ryzen 5950X,
# whose physical cores are its even lanes, so that no two timed runs shared an
# SMT sibling. Reproducing the shape of the latency distribution does not need
# this; comparing absolute latencies against the paper does.
# export TASKSET_CORES="0-31:2"          # what the paper's numbers were measured with
