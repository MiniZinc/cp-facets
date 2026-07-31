#!/bin/bash
# End-to-end smoke test, in minutes rather than the eleven hours of the sweep.
#
#   ./smoke.sh
#
# Two independent halves, and the first one always runs:
#
#   A  ANALYSIS of the shipped measurements. Needs no solver, no MiniZinc and
#      no benchmark suite. This is the path that matters for checking the
#      paper's numbers, so it is the one that must never break.
#
#   B  A THREE-PROBLEM SWEEP through the real harness, into a scratch results
#      directory that cannot touch the published data. Needs a built huub,
#      MiniZinc and the benchmark suite; skipped with an explanation if any is
#      missing. Roughly 15 minutes: the nav stage dominates, and its
#      per-instance budget means the --hours cap can only stop it between
#      instances, so the chain stage may not be reached at all. That is the
#      harness behaving as designed, and the log says so.
#
# Exit status is non-zero if anything that ran, failed.

set -u
# `| head` must not mask a failing python: without pipefail every check
# below would report the status of `head` instead.
set -o pipefail
HERE="$(cd "$(dirname "$0")" && pwd)"
cd "$HERE" || exit 2
rc=0

# A venv is needed only for the figure scripts; verify_claims.py is stdlib-only.
PY="python3"
[ -x "$HERE/.venv/bin/python" ] && PY="$HERE/.venv/bin/python"
have_mpl=$($PY -c "import matplotlib" 2>/dev/null && echo yes || echo no)

step() { printf '\n\033[1m== %s\033[0m\n' "$*"; }
fail() { printf '   FAILED: %s\n' "$*"; rc=1; }

step "configuration"
python3 config.py || fail "config.py"

# ---------------------------------------------------------------- A: analysis
step "A1  verify_claims.py against the shipped results/  (stdlib only)"
if python3 verify_claims.py | tail -3; then
  echo "   -> every paper number recomputed; 0 unexplained differences"
else
  fail "verify_claims.py reported unexplained differences"
fi

step "A2  regenerate one table from the shipped results/"
if [ "$have_mpl" = yes ]; then
  # Into scratch, so the published out/ is never overwritten by a smoke run.
  smoke_out="$(mktemp -d)/out"
  if OUT_DIR="$smoke_out" $PY analysis/table1_coverage.py | head -12; then
    echo "   -> wrote $(ls "$smoke_out" | wc -l | tr -d ' ') files to $smoke_out"
    echo "   -> diff against the published table with:"
    echo "      diff $smoke_out/table1_coverage.csv out/table1_coverage.csv"
  else
    fail "analysis/table1_coverage.py"
  fi
else
  echo "   SKIPPED: matplotlib not importable by $PY"
  echo "   python3 -m venv .venv && .venv/bin/pip install -r requirements.txt"
fi

# ---------------------------------------------------------------- B: sweep
step "B   three-problem sweep through the harness"
if ! python3 -c "import config; config.require('HUUB_BIN','HUUB_MZN_LIB','MINIZINC_BIN','BENCHMARKS_DIR')" 2>/dev/null; then
  echo "   SKIPPED: the sweep needs a built solver, MiniZinc and the benchmark"
  echo "   suite. See config.example.sh. Missing:"
  python3 -c "import config; config.require('HUUB_BIN','HUUB_MZN_LIB','MINIZINC_BIN','BENCHMARKS_DIR')" 2>&1 \
    | sed 's/^/     /'
  echo
  echo "   The analysis above is unaffected — it reads the shipped results/."
  exit $rc
fi

scratch="$(mktemp -d)"
echo "   scratch results dir: $scratch/results"
echo "   (the published results/ is read-only for this test)"
if RESULTS_DIR="$scratch/results" FZN_CACHE="$scratch/fzn" \
     python3 run.py --problems accap,cvrp,openshop \
                    --stages coverage,scaling,nav,chain \
                    --workers 4 --hours 0.2; then
  echo
  wc -l "$scratch/results"/*.jsonl 2>/dev/null | sed 's/^/   /'
else
  fail "run.py"
fi

step "B2  analyse what the sweep just produced"
if [ "$have_mpl" = yes ]; then
  RESULTS_DIR="$scratch/results" OUT_DIR="$scratch/out" \
    $PY analysis/table1_coverage.py | head -12 || fail "table1 over the smoke run"
else
  RESULTS_DIR="$scratch/results" python3 verify_claims.py --only setup \
    | head -12 || true
  echo "   (verdicts will not MATCH: three problems, not 178 — the point is"
  echo "    that the harness ran end to end and the analysis reads its output)"
fi

printf '\n%s\n' "smoke test finished (exit $rc); scratch left in $scratch"
exit $rc
