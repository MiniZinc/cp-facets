#!/usr/bin/env python3
"""Where everything lives — the harness's one source of paths.

Every path the experiments need comes from an environment variable with a
sensible default, so the same code runs on the benchmark machine, on a laptop,
and inside the paper's code-and-data supplement.  Nothing here names a machine
or a home directory.  `config.example.sh` documents the variables and the
values the published run used.

The single most important property: **the analysis path needs no configuration
at all.**  `RESULTS_DIR` defaults to the `results/` directory shipped beside
this file, so every figure, table and `verify_claims.py` runs against the
published measurements without a solver build, a MiniZinc install or the
benchmark suite.  Only re-running the sweep itself (`run.py`) needs the rest,
and each of those is resolved lazily and reported by name if it is missing.

    python3 config.py        # print the resolved configuration and what is usable

Variables
---------
  RESULTS_DIR      where measurements are read from and written to
  OUT_DIR          where regenerated figures and tables are written
  FZN_CACHE        flatten cache shared by every stage (regenerable scratch)
  HUUB_BIN         the `huub` binary built from the patched tree
  HUUB_MZN_LIB     the solver's MiniZinc library (`share/minizinc/huub`)
  MINIZINC_BIN     the `minizinc` executable used to flatten
  BENCHMARKS_DIR   the MiniZinc benchmark suite's `problems/` directory
  TASKSET_CORES    cores to pin timed runs to; empty (the default) means no
                   pinning at all, i.e. no dependency on Linux `taskset`
"""

import os
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent          # experiments/


def _env(name):
    v = os.environ.get(name, "").strip()
    return Path(v).expanduser() if v else None


def _first(candidates):
    return next((p for p in candidates if p and p.exists()), None)


# The Huub checkout with the facets engine.  In this repository it is the
# `huub/` submodule beside `experiments/`; the other candidates cover the layout
# the work was originally done in (`experiments/facet-eval/` inside the Huub
# checkout).  Anything else sets HUUB_BIN and HUUB_MZN_LIB explicitly.
_TREES = [HERE.parent / "huub", HERE.parents[1], HERE.parents[1] / "huub",
          HERE.parents[2] / "huub"]

# ---------------------------------------------------------------- data
# Defaults chosen so the analysis works out of the box.
RESULTS_DIR = _env("RESULTS_DIR") or HERE / "results"
FZN_CACHE = _env("FZN_CACHE") or HERE / "fzn"
# Where the figures and tables are written. Separate from RESULTS_DIR so that
# regenerating from the shipped measurements lands beside them for diffing,
# while a smoke run can be pointed at scratch and cannot overwrite `out/`.
OUT_DIR = _env("OUT_DIR") or HERE / "out"

# ---------------------------------------------------------------- tools
HUUB_BIN = _env("HUUB_BIN") or _first(
    [t / "target/release/huub" for t in _TREES])
HUUB_MZN_LIB = _env("HUUB_MZN_LIB") or _first(
    [t / "share/minizinc/huub" for t in _TREES])
MINIZINC_BIN = _env("MINIZINC_BIN") or (
    Path(shutil.which("minizinc")) if shutil.which("minizinc") else None)
BENCHMARKS_DIR = _env("BENCHMARKS_DIR")

# ---------------------------------------------------------------- cpu pinning
# The published timings ran one job per PHYSICAL core of a Ryzen 5950X, whose
# physical cores are the even lanes (`0-31:2`), so that no two timed runs shared
# an SMT sibling.  Reproducing the *distribution* does not need this; comparing
# absolute latencies against the paper does.  Empty means no `taskset`, which is
# also what makes the harness runnable off Linux.
def _cores(spec):
    """Parse `0-31:2` or `0,2,4` into a list of core numbers; '' -> []."""
    spec = (spec or "").strip()
    if not spec:
        return []
    out = []
    for part in spec.split(","):
        part = part.strip()
        if not part:
            continue
        if "-" in part:
            rng, _, step = part.partition(":")
            lo, _, hi = rng.partition("-")
            out.extend(range(int(lo), int(hi) + 1, int(step or 1)))
        else:
            out.append(int(part))
    return out


TASKSET_CORES = _cores(os.environ.get("TASKSET_CORES"))
if TASKSET_CORES and not shutil.which("taskset"):
    print("config: TASKSET_CORES is set but `taskset` is not on PATH — "
          "running unpinned", file=sys.stderr)
    TASKSET_CORES = []


# ---------------------------------------------------------------- checking
_NEEDED = {
    "HUUB_BIN": ("the patched huub binary", "cargo build --release"),
    "HUUB_MZN_LIB": ("Huub's MiniZinc library", "share/minizinc/huub in the checkout"),
    "MINIZINC_BIN": ("the minizinc executable", "install MiniZinc >= 2.9.7"),
    "BENCHMARKS_DIR": ("the MiniZinc benchmark suite",
                       "clone minizinc/minizinc-benchmarks and point at its problems/"),
}


def require(*names):
    """Fail loudly, and by name, before a stage does any work.

    Called by the stages that actually need a tool, never at import time — so
    the analysis scripts, which need none of this, always import cleanly.
    """
    missing = [n for n in names if globals().get(n) is None]
    if not missing:
        return
    lines = ["missing configuration:"]
    for n in missing:
        what, how = _NEEDED.get(n, ("", ""))
        lines.append(f"  {n:15} {what}  ({how})")
    lines.append("")
    lines.append("Set them in the environment, or copy config.example.sh to "
                 "config.sh, edit, and `source config.sh`.")
    raise SystemExit("\n".join(lines))


def describe():
    """The resolved configuration, for `python3 config.py` and for smoke.sh."""
    # RESULTS_DIR and FZN_CACHE are outputs: they are created on demand, so a
    # path that does not exist yet is not a problem.  The four tools are inputs.
    rows = [("RESULTS_DIR", RESULTS_DIR, False), ("OUT_DIR", OUT_DIR, False),
            ("FZN_CACHE", FZN_CACHE, False),
            ("HUUB_BIN", HUUB_BIN, True), ("HUUB_MZN_LIB", HUUB_MZN_LIB, True),
            ("MINIZINC_BIN", MINIZINC_BIN, True),
            ("BENCHMARKS_DIR", BENCHMARKS_DIR, True)]
    out = []
    for name, val, is_input in rows:
        if val is None:
            mark = "-- "
        elif Path(val).exists():
            mark = "ok "
        else:
            mark = "MISSING" if is_input else "new"
        src = "env" if os.environ.get(name) else "default"
        out.append(f"  [{mark:>7}] {name:15} {val if val else '(unset)'}"
                   f"{'' if val is None else f'   [{src}]'}")
    out.append(f"  [{'ok ':>7}] {'TASKSET_CORES':15} "
               f"{TASKSET_CORES if TASKSET_CORES else '(unpinned)'}")
    return "\n".join(out)


if __name__ == "__main__":
    print("experiments configuration\n")
    print(describe())
    print()
    have_analysis = RESULTS_DIR.exists() and any(RESULTS_DIR.glob("*.jsonl"))
    have_sweep = all(globals()[n] is not None for n in _NEEDED)
    print(f"  analysis (verify_claims.py, analysis/*.py): "
          f"{'READY' if have_analysis else 'no measurements in RESULTS_DIR'}")
    print(f"  re-running the sweep (run.py):              "
          f"{'READY' if have_sweep else 'needs the entries marked -- above'}")
