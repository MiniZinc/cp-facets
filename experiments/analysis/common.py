#!/usr/bin/env python3
"""Shared analysis helpers for the facet evaluation figures/tables.

Design goals mirroring the harness scripts:
  * Every derived number states its denominator; nothing is hardcoded.
  * `skipped-empty` resume-sentinel records are dropped on load (they are
    bookkeeping, not data).
  * The load-bearing native-vs-decomposed split is defined ONCE here, by
    joining each problem's metadata `globals` against Huub's native propagator
    set, so every latency figure segments the same way.

Paths come from `config.py` (i.e. from the environment, with defaults that need
no configuration): `RESULTS_DIR` selects the measurements, and everything here
works against the shipped `results/` with no solver, no MiniZinc and no
benchmark suite. `BENCHMARKS_DIR` is optional and used only by the
native-vs-decomposed join below, which degrades to `none` without it.
"""
import json
import os
import statistics
import sys
from pathlib import Path

# ---------------------------------------------------------------- paths
EVAL = Path(__file__).resolve().parents[1]          # experiments/facet-eval
sys.path.insert(0, str(EVAL))
import config  # noqa: E402  (needs the path insert above)
import benchmark_errata  # noqa: E402

RESULTS = config.RESULTS_DIR
OUT = config.OUT_DIR
OUT.mkdir(parents=True, exist_ok=True)

# The benchmark suite is OPTIONAL and used only by the globals join below,
# which reads each problem's metadata.json. It is not shipped (it is public and
# cited), so without BENCHMARKS_DIR the join is unavailable — and says so,
# rather than quietly reporting every problem as having no globals.
BENCH = config.BENCHMARKS_DIR
HAVE_BENCH = BENCH is not None and BENCH.exists()

# ---------------------------------------------------------------- loading
def exists(stage_file):
    """Whether a results file is present (stages added later may not be)."""
    return (RESULTS / f"{stage_file}.jsonl").exists()


def load(stage_file, stage=None):
    """Load a results JSONL, dropping resume sentinels. Optionally filter to
    one `stage` value (files can hold several sub-stages).

    Each record's optimisation direction is corrected for the benchmark
    suite's known metadata errors (see `benchmark_errata.py`); the recorded
    value is kept in `kind_recorded`."""
    recs = []
    with open(RESULTS / f"{stage_file}.jsonl") as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            r = json.loads(line)
            if r.get("status") == "skipped-empty":
                continue
            if stage is None or r.get("stage") == stage:
                recs.append(benchmark_errata.correct(r))
    return recs

# ---------------------------------------------------------------- globals join
# Huub's native propagators, expressed as the metadata-level global names that
# map onto them. Anything a problem uses that is NOT in this set decomposes to
# MiniZinc's redefinition (correct but slow), which is the whole reason the
# latency distribution is bimodal.
#   all_different            -> all_different_int
#   diffn/_nonstrict/_k      -> diffn family
#   disjunctive              -> disjunctive_strict
#   table                    -> table_int
NATIVE_META = {
    "all_different",
    "cumulative",
    "diffn", "diffn_nonstrict", "diffn_nonstrict_k",
    "disjunctive",
    "regular",
    "table",
    "seq_precede_chain",
    "value_precede_chain",
}


def _meta(problem):
    try:
        return json.loads((BENCH / problem / "metadata.json").read_text())
    except Exception:
        return {}


def globals_of(problem):
    return _meta(problem).get("globals") or []


def kind_of(problem):
    return benchmark_errata.kind(problem, _meta(problem).get("kind"))


def native_class(problem):
    """Three-way: 'none' (no globals), 'native' (all globals native), or
    'decomposed' (>=1 non-native global) — or 'unknown' without the suite,
    which is NOT the same as 'none' and must not be reported as it."""
    if not HAVE_BENCH:
        return "unknown"
    g = globals_of(problem)
    if not g:
        return "none"
    return "native" if all(x in NATIVE_META for x in g) else "decomposed"


def is_native(problem):
    """The paper's binary split: a problem is on the NATIVE side unless it uses
    a global Huub does not propagate natively (no-global problems are native)."""
    return native_class(problem) != "decomposed"


def nonnative_globals(problem):
    return sorted(x for x in globals_of(problem) if x not in NATIVE_META)

# ---------------------------------------------------------------- stats
def pct(xs, p):
    xs = sorted(xs)
    if not xs:
        return None
    if len(xs) == 1:
        return xs[0]
    return statistics.quantiles(xs, n=100)[min(p, 99) - 1]


# Interactivity bands fixed up front (plan §1): <100ms instant, <1s
# interactive, <10s tolerable, else not interactive.
BANDS = ((0.1, "<100ms"), (1.0, "<1s"), (10.0, "<10s"))


def band_counts(times):
    """List of (label, count_below, n) for the interactivity cut-offs."""
    n = len(times)
    return [(lbl, sum(1 for t in times if t < c), n) for c, lbl in BANDS]

# ---------------------------------------------------------------- table output
def esc(s):
    """Escape ARBITRARY free text (problem/global names) for a LaTeX cell.
    Use this on data that may contain `_`, `%`, `&`, `#`; do NOT use it on cells
    that already contain deliberate LaTeX markup ($<$, \\%, $\\geq$ ...)."""
    s = str(s)
    for a, b in (("\\", r"\textbackslash{}"), ("_", r"\_"), ("%", r"\%"),
                 ("&", r"\&"), ("#", r"\#"), ("~", r"\textasciitilde{}")):
        s = s.replace(a, b)
    return s


def _plain(s):
    """LaTeX cell -> readable plain text for the CSV mirror."""
    s = str(s)
    for a, b in ((r"$\geq$", ">="), (r"$\leq$", "<="), (r"$\rightarrow$", "->"),
                 (r"$<$", "<"), (r"$>$", ">"), (r"$-$", "-"),
                 (r"\textbackslash{}", "\\"), (r"\_", "_"), (r"\%", "%"),
                 (r"\&", "&"), (r"\#", "#"), (r"\times", "x"),
                 ("$", ""), ("~", " ")):
        s = s.replace(a, b)
    return s


def write_table(stem, header, rows, caption, label, colspec=None,
                rules_after=()):
    """Emit `<stem>.csv` (plain text) and `<stem>.tex` (booktabs) into OUT.

    Cells are emitted VERBATIM into the .tex (they are raw LaTeX); wrap any
    free-text value in esc() at the call site. The .csv gets a de-LaTeX'd mirror.
    rules_after: row indices after which to draw a \\midrule (0-based).
    """
    import csv
    csv_path = OUT / f"{stem}.csv"
    with open(csv_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow([_plain(h) for h in header])
        w.writerows([[_plain(c) for c in row] for row in rows])

    ncol = len(header)
    colspec = colspec or ("l" + "r" * (ncol - 1))
    lines = [
        r"% auto-generated by analysis/" + stem,
        r"\begin{table}[t]",
        r"  \centering",
        r"  \caption{" + caption + "}",
        r"  \label{" + label + "}",
        r"  \begin{tabular}{" + colspec + "}",
        r"    \toprule",
        "    " + " & ".join(str(h) for h in header) + r" \\",
        r"    \midrule",
    ]
    for i, row in enumerate(rows):
        lines.append("    " + " & ".join(str(c) for c in row) + r" \\")
        if i in rules_after:
            lines.append(r"    \midrule")
    lines += [r"    \bottomrule", r"  \end{tabular}", r"\end{table}", ""]
    tex_path = OUT / f"{stem}.tex"
    tex_path.write_text("\n".join(lines))
    return csv_path, tex_path


if __name__ == "__main__":
    print(f"RESULTS = {RESULTS}")
    print(f"BENCH   = {BENCH}")
    print(f"OUT     = {OUT}")
    import collections
    cov = load("coverage")
    cls = collections.Counter(native_class(p) for p in {r["problem"] for r in cov})
    print(f"native-class over {sum(cls.values())} problems: {dict(cls)}")
