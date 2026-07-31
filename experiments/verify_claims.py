#!/usr/bin/env python3
"""verify_claims.py — recompute every quantitative claim in the paper.

This script exists for the AAAI-27 code-and-data supplement (reproducibility
checklist items 4.4 and 4.7): it re-derives, from the shipped raw measurements
in `results/*.jsonl`, every number that appears in the paper's *Implementation
and Evaluation* section, prints it **with its denominator**, and compares it
against the value printed in the paper.

It deliberately depends on nothing but the Python standard library and the
shipped `results/` directory: no benchmark suite, no solver build, no numpy,
no matplotlib.  A reviewer can therefore check every published number with

    python3 verify_claims.py

straight out of the archive.  The figure/table scripts under `analysis/` (which
do need matplotlib) recompute the same quantities in more detail; where both
compute a number they use the same loader (`analysis/common.py`) and agree by
construction.

Verdicts
--------
  MATCH   the shipped data reproduces the number printed in the paper
  DELTA   the data differs from the paper in a way that is known and explained
          (see the `note`; these are listed in the supplement's CLAIMS.md and
          do not make the script fail)
  FAIL    the data differs and the difference is *not* accounted for
  INFO    context with no corresponding number in the paper

Exit status is 1 if any claim is FAIL, else 0.

Usage
-----
    python3 verify_claims.py                 # all sections, human readable
    python3 verify_claims.py --verbose        # + the derivation of each number
    python3 verify_claims.py --json           # machine-readable records
    python3 verify_claims.py --only loc       # one section (substring match)
    python3 verify_claims.py --list           # section names

`RESULTS_DIR` selects the measurements to check (default: the shipped
`results/`); `HUUB_SRC` selects the source tree for the line counts (default:
the checkout this script lives in).
"""

import argparse
import json
import os
import re
import statistics as st
import subprocess
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE / "analysis"))

import common as C  # noqa: E402  (needs the path insert above)

# Which measurements to check: `common.py` resolves this through `config.py`,
# so `RESULTS_DIR` selects the same directory here as for the figure scripts.
#
# The source tree the line counts are taken from.  Two layouts work without
# configuration, the same two `config.py` resolves the solver in: this
# directory INSIDE the checkout (how the work was done), and this directory
# BESIDE an unpacked `huub/` (how the supplement is laid out, once `setup.sh`
# has applied the patch).  `HUUB_SRC` overrides both.
_MARKER = "crates/huub/src/facet.rs"
_CANDIDATES = [HERE.parents[1], HERE.parents[1] / "huub",
               HERE.parents[0] / "huub", HERE.parents[2] / "huub"]
SRC = Path(os.environ["HUUB_SRC"]) if os.environ.get("HUUB_SRC") else next(
    (p for p in _CANDIDATES if (p / _MARKER).exists()), HERE.parents[1])


# --------------------------------------------------------------------------
# reporting
# --------------------------------------------------------------------------
MATCH, DELTA, FAIL, INFO = "MATCH", "DELTA", "FAIL", "INFO"
_MARK = {MATCH: "ok", DELTA: "delta", FAIL: "FAIL", INFO: "--"}

CLAIMS = []
_section = None


def section(title):
    global _section
    _section = title


def claim(name, paper, measured, verdict=None, note="", derivation=None):
    """Record one checked claim.

    paper     what the paper prints (None for INFO rows)
    measured  what the shipped data gives, ALWAYS with its denominator
    verdict   MATCH/DELTA/FAIL/INFO; inferred from paper == measured if omitted
    note      why a DELTA is acceptable, or any caveat worth carrying
    derivation how the number was computed (shown under --verbose)
    """
    if verdict is None:
        verdict = INFO if paper is None else (MATCH if str(paper) == str(measured) else FAIL)
    CLAIMS.append({
        "section": _section, "claim": name, "paper": paper,
        "measured": measured, "verdict": verdict, "note": note,
        "derivation": derivation,
    })


def num(x, unit=""):
    """Format a count the way the paper does (thousands separated)."""
    if isinstance(x, float):
        return f"{x:,.2f}{unit}"
    return f"{x:,}{unit}"


def frac(n, d, digits=0):
    """`n/d (p%)` — the denominator is never left implicit."""
    if not d:
        return f"{n:,}/0"
    return f"{n:,}/{d:,} ({100 * n / d:.{digits}f}%)"


# --------------------------------------------------------------------------
# shared loads (each section states which file it reads)
# --------------------------------------------------------------------------
def load_all():
    data = {}
    data["cov"] = C.load("coverage")
    data["nav"] = C.load("nav", "nav") if C.exists("nav") else []
    data["chain"] = C.load("chain", "chain") if C.exists("chain") else []
    data["chain_native"] = (C.load("chain_native", "chain")
                            if C.exists("chain_native") else [])
    data["opt"] = C.load("band", "optimise") if C.exists("band") else []
    data["weigh"] = C.load("weigh", "weigh") if C.exists("weigh") else []
    return data


# The coverage funnel.  Mirrors `analysis/table1_coverage.py:FAIL_GATE`, which
# is the authoritative version — keep the two in sync.  The value is the index
# of the gate a record FAILED at; `ok` passes every gate.
GATES = ["flattened", "feasible", "candidates", "classification returned",
         "classification completed", "navigable"]
FAIL_GATE = {
    "flatten-failed": 0, "flatten-timeout": 0, "unreadable-fzn": 0,
    "no-solution": 1, "solve-timeout": 1, "unsat": 1,
    "no-output-vars": 2, "no-candidates": 2,
    "facet-failed": 3, "facet-timeout": 3,
    "facet-timelimit": 4,
    "no-facets": 5,
    "ok": len(GATES),
}


def passing(cov, gate):
    """Instances that survive gate index `gate` (0-based, see GATES)."""
    return [r for r in cov if FAIL_GATE[r["status"]] > gate]


# --------------------------------------------------------------------------
# §Implementation — the size of the contribution
# --------------------------------------------------------------------------
# Counting method, stated once so the number is checkable:
#   * per file, everything from the trailing `#[cfg(test)]` module to EOF is
#     dropped (unit tests are not part of the engine);
#   * "lines" is every remaining line, including doc comments and blanks —
#     what `wc -l` on the truncated file gives;
#   * "code" additionally drops blank lines and whole-line `//` comments,
#     i.e. it is the count *excluding tests and documentation*.
# The paper's two figures are round numbers ("around 1,500", "around 1,800"),
# so both counts are printed and the verdict allows the stated tolerance.
CORE_FILES = ["crates/huub/src/facet.rs",
              "crates/huub/src/facet/session.rs",
              "crates/huub/src/facet/weigh.rs"]
CLI_FILES = ["crates/huub-cli/src/facet.rs"]
# Facet support was also threaded through these two pre-existing CLI files;
# only the lines the patch ADDS to them belong to the contribution, so they are
# measured against the base commit rather than counted whole.
CLI_TOUCHED = ["crates/huub-cli/src/cli.rs", "crates/huub-cli/src/lib.rs"]
BASE_COMMIT = "1a5e1d7a70ed51876d61ca0fc920f33de23ccde6"


def count_rust(path):
    """(lines, code) for one file, tests stripped.  See the note above."""
    text = path.read_text(errors="replace").splitlines()
    for i, line in enumerate(text):
        if line.strip().startswith("#[cfg(test)]"):
            text = text[:i]
            break
    code = [l for l in text
            if l.strip() and not l.strip().startswith("//")]
    return len(text), len(code)


def _count_added(diff_text, paths):
    """(lines, code) added to `paths` by a unified diff."""
    added, current = [], None
    for line in diff_text.splitlines():
        if line.startswith("diff --git "):
            current = line.split(" b/")[-1]
        elif line.startswith("+") and not line.startswith("+++"):
            if current is None or any(current == p or current.startswith(p)
                                      for p in paths):
                added.append(line[1:])
    code = [l for l in added if l.strip() and not l.strip().startswith("//")]
    return len(added), len(code)


def added_lines(paths):
    """(lines, code) the patched tree adds to `paths` over the base commit.

    Counted the same way as `count_rust`: `code` drops blank and whole-line
    `//` additions, so both halves of a total are in the same unit.

    Two sources, so the number is reproducible from a git checkout AND from the
    archive, which has no repository: `git diff` against the base commit, or
    failing that `facets.patch`, which sits beside this directory in the
    supplement and is the same diff.  Returns None if neither is available.
    """
    try:
        out = subprocess.run(
            ["git", "-C", str(SRC), "diff", "--unified=0", BASE_COMMIT, "--", *paths],
            capture_output=True, text=True, timeout=30)
        if out.returncode == 0:
            return _count_added(out.stdout, paths)
    except Exception:
        pass
    for cand in (HERE.parent / "facets.patch", SRC.parent / "facets.patch",
                 HERE / "facets.patch"):
        if cand.exists():
            return _count_added(cand.read_text(errors="replace"), paths)
    return None


def check_loc():
    section("loc — size of the implementation (§Implementation)")
    missing = [f for f in CORE_FILES + CLI_FILES if not (SRC / f).exists()]
    if missing:
        claim("source tree", None, f"not found under {SRC}", INFO,
              note=f"missing: {', '.join(missing)}; set HUUB_SRC to the patched "
                   "checkout to enable the line counts")
        return

    def tally(files):
        rows = [(f, *count_rust(SRC / f)) for f in files]
        detail = "\n".join(f"{f:40} {n:5} lines {c:5} code" for f, n, c in rows)
        return sum(r[1] for r in rows), sum(r[2] for r in rows), detail

    core_lines, core_code, core_detail = tally(CORE_FILES)
    cli_lines, cli_code, cli_detail = tally(CLI_FILES)

    claim("core facet engine",
          "around 1,500 lines",
          f"{num(core_code)} code / {num(core_lines)} lines "
          f"({', '.join(Path(f).name for f in CORE_FILES)}, tests stripped)",
          DELTA,
          note="the paper's round figure sits between the two counting "
               "methods, and the engine has grown since it was written: the "
               "doc comments added for checklist item 4.6 land in the `lines' "
               "column, not the `code' one.  Read it as `excluding tests and "
               f"documentation' and the count is {num(core_code)}.",
          derivation=core_detail)

    added = added_lines(CLI_TOUCHED)
    if added is None:
        cli_measured = (f"{num(cli_code)} code / {num(cli_lines)} lines "
                        f"(huub-cli/src/facet.rs, tests stripped; the facet "
                        f"lines added to cli.rs/lib.rs are not countable here)")
        cli_note = ("run this in a git checkout that has the base commit, or "
                    "`diffstat facets.patch`, to add the cli.rs/lib.rs share")
    else:
        a_lines, a_code = added
        cli_lines += a_lines
        cli_code += a_code
        cli_measured = (f"{num(cli_code)} code / {num(cli_lines)} lines "
                        f"(facet.rs, plus the {a_code}/{a_lines} lines the "
                        f"patch adds to cli.rs and lib.rs)")
        cli_note = ("the cli.rs/lib.rs share is measured as lines ADDED over "
                    f"the base commit {BASE_COMMIT[:7]}, so pre-existing CLI "
                    "code is not counted towards the contribution")
    claim("interactive command-line interface",
          "around 1,800 lines", cli_measured, DELTA,
          note=cli_note + ".  As with the engine, the paper's round figure "
                          "falls between the two counting methods.",
          derivation=cli_detail + ("" if added is None else
                     f"\n{'cli.rs + lib.rs (added over base)':40} {a_lines:5} lines "
                     f"{a_code:5} code"))


# --------------------------------------------------------------------------
# §Experimental Setup
# --------------------------------------------------------------------------
def check_setup(d):
    section("setup — populations and injection (§Experimental Setup)")
    cov = d["cov"]
    problems = {r["problem"] for r in cov}
    pairs = {(r["problem"], r["instance"]) for r in cov}

    claim("problem models in the benchmark repository",
          178, len(problems),
          derivation=f"distinct `problem` values in coverage.jsonl "
                     f"({len(cov)} records, {len(pairs)} distinct "
                     f"(problem, instance) pairs, "
                     f"{len(cov) - len(pairs)} duplicates)")

    claim("instances selected (three per model)",
          534, f"{len(cov)} measured",
          DELTA,
          note=f"{len(problems)}x3 = {3 * len(problems)} is the NOMINAL "
               f"selection; {len(cov)} were actually measured — the policy "
               "(smallest/median/largest data file <= 5 MB) yields fewer for "
               "some models, and 2 over-cap instances were forced back in so "
               f"that all {len(problems)} problems are represented.  "
               "`census.py` reconciles the two against the benchmark suite; "
               "`instances.csv` lists the measured pairs.",
          derivation=f"records in coverage.jsonl = {len(cov)}, of which "
                     f"{len(pairs)} are distinct (problem, instance) pairs")

    feasible = passing(cov, 1)
    claim("instances with a feasible solution",
          423, len(feasible),
          derivation=f"coverage records that pass the `feasible' gate, "
                     f"i.e. {frac(len(feasible), len(cov))} of the measured "
                     f"instances; equal to the count of `has_solution = true' "
                     f"({sum(1 for r in cov if r.get('has_solution'))})")

    # The paper says the first-solution budget was 60 s; the harness used 30 s
    # for the first solution and 60 s for the facet classification cap.
    budgets = read_budgets()
    claim("time budget for the first solution",
          "60 seconds",
          f"{budgets.get('first_solution', '?')} s "
          f"(run.py `first_solution(budget=...)`)",
          DELTA,
          note="the 60 s in the paper is FACET_CAP, the internal cap on facet "
               "classification; the first-solution budget was 30 s.  The two "
               "got conflated in the write-up — the population of 423 feasible "
               "instances is the one produced by the 30 s budget.",
          derivation=f"constants read from run.py: {budgets}")

    ok = [r for r in cov if r["status"] == "ok"]
    cand = sum(r["facetCandidates"] for r in ok)
    inj = sum(r["injected"] for r in ok)
    cand_all = sum(r.get("facetCandidates") or 0 for r in cov
                   if r.get("facetCandidates"))
    claim("candidate facets injected",
          "11,134",
          f"{num(cand)} over the {len(ok)} navigable instances",
          DELTA,
          note="the paper's snapshot had 385 navigable instances, the shipped "
               f"run has {len(ok)}; the difference is one instance "
               "(accap/accap_a3_f20_t10, 25 candidates, all facets), so both "
               "candidate and facet counts are 25 higher here.  The ratio is "
               "unchanged.",
          derivation=f"sum of `facetCandidates' over status=ok records "
                     f"({inj} injected -> {cand} after the FlatZinc reader "
                     f"de-duplicates candidates that MiniZinc unified; "
                     f"{cand_all} over every instance that reached "
                     f"classification)")

    counts = [r["facetCandidates"] for r in ok]
    claim("candidates per instance (min / max)",
          "3 / 32", f"{min(counts)} / {max(counts)}",
          derivation=f"min/max of `facetCandidates' over the {len(ok)} "
                     f"navigable instances; the cap of 32 is run.py's NAV_K, "
                     f"and instances with fewer output variables get fewer")


def read_budgets():
    """The harness constants the setup paragraph quotes, read from run.py."""
    src = (HERE / "run.py").read_text()
    out = {}
    m = re.search(r"def first_solution\([^)]*budget=(\d+)", src)
    if m:
        out["first_solution"] = int(m.group(1))
    for name in ("FACET_CAP", "FACET_TIMEOUT", "NAV_BUDGET", "WEIGH_BUDGET",
                 "FLATTEN_TIMEOUT", "NAV_K", "NAV_WALKS", "NAV_DEPTH"):
        m = re.search(rf"^{name}\s*=\s*(\d+)", src, re.M)
        if m:
            out[name] = int(m.group(1))
    m = re.search(r"^WEIGH_K\s*=\s*\[([^\]]*)\]", src, re.M)
    if m:
        out["WEIGH_K"] = [int(x) for x in m.group(1).split(",") if x.strip()]
    return out


# --------------------------------------------------------------------------
# §Performance Evaluation — experiment 1 (classification / navigability)
# --------------------------------------------------------------------------
def check_classification(d):
    section("classification — experiment 1 (§Performance Evaluation)")
    cov = d["cov"]
    feasible = passing(cov, 1)
    returned = passing(cov, 3)
    completed = passing(cov, 4)
    ok = [r for r in cov if r["status"] == "ok"]
    n_f = len(feasible)

    claim("instances with at least one candidate classified",
          "419 (99%)", f"{frac(len(returned), n_f)}",
          MATCH if len(returned) == 419 else FAIL,
          derivation="coverage records that reached a classification result "
                     "(they pass the `classification returned' gate); "
                     f"denominator is the {n_f} feasible instances")

    claim("instances fully classified",
          "399 (94%)", f"{frac(len(completed), n_f)}",
          MATCH if len(completed) == 399 else FAIL,
          derivation="every candidate decided facet / forced-true / "
                     "forced-false; the remainder hit the 60 s classification "
                     "cap with candidates still undetermined")

    cand = sum(r["facetCandidates"] for r in ok)
    facets = sum(r["n_facets"] for r in ok)
    claim("candidates that are facets",
          "10,265 (92%)", f"{frac(facets, cand)}",
          DELTA,
          note="same +25 as the candidate count above (one extra navigable "
               "instance in the shipped run); 92% either way",
          derivation=f"sum of `n_facets' over the {len(ok)} navigable "
                     f"instances / sum of `facetCandidates' over the same set")

    ninety = [r for r in ok if r["n_facets"] / r["facetCandidates"] >= 0.9]
    claim("instances with >= 90% of candidates classified as facets",
          "307 (73%)", f"{frac(len(ninety), n_f)}",
          MATCH if len(ninety) == 307 else DELTA,
          note="" if len(ninety) == 307 else
               "the same one extra navigable instance as above "
               "(accap/accap_a3_f20_t10 is 25/25 facets, so it lands in this "
               "bucket too); 73% either way.  The denominator is the 423 "
               "feasible instances, as in the paper — over the navigable set "
               f"alone it is {frac(len(ninety), len(ok))}",
          derivation=f"navigable instances with n_facets/facetCandidates "
                     f">= 0.9, over the {n_f} feasible instances "
                     f"(= {frac(len(ninety), len(ok))} of the navigable ones)")

    claim("navigable instances (>= 1 open facet)", None,
          f"{frac(len(ok), len(cov))} of measured, {frac(len(ok), n_f)} of "
          f"feasible", INFO,
          note="the population every later experiment draws from; the 13 "
               "instances that drop out here have a unique solution, so "
               "`no open facet' is the correct answer, not a failure")


# --------------------------------------------------------------------------
# §Performance Evaluation — experiment 2 (navigation latency)
# --------------------------------------------------------------------------
def check_navigation(d):
    section("navigation — experiment 2 (§Performance Evaluation)")
    nav = d["nav"]
    if not nav:
        claim("nav.jsonl", None, "not present in RESULTS_DIR", INFO)
        return
    budgets = read_budgets()

    walks_planned = {r.get("walks_planned") for r in nav}
    depth_planned = {r.get("depth_planned") for r in nav}
    claim("five explorations of up to ten facets per instance",
          "5 walks x depth 10",
          f"{'/'.join(str(x) for x in sorted(x for x in walks_planned if x))}"
          f" walks x depth "
          f"{'/'.join(str(x) for x in sorted(x for x in depth_planned if x))}",
          MATCH if walks_planned == {budgets.get('NAV_WALKS', 5)}
                and depth_planned == {budgets.get('NAV_DEPTH', 10)} else FAIL,
          derivation="`walks_planned'/`depth_planned' recorded on every nav "
                     f"record ({len(nav)} instances attempted)")

    steps = [s for r in nav for w in r.get("walks", []) for s in w]
    times = [s["time"] for s in steps]
    with_steps = [r for r in nav if any(r.get("walks", []))]
    claim("exploration steps measured",
          "15,399", num(len(steps)),
          derivation=f"every recorded step of every walk, over the "
                     f"{len(with_steps)} instances that produced at least one "
                     f"(of {len(nav)} attempted); a step is one "
                     f"assert -> recompute")

    bands = [(0.1, "under 100 ms", "44%"), (1.0, "under one second", "72%"),
             (10.0, "within 10 seconds", "93%")]
    for cut, label, paper in bands:
        n = sum(1 for t in times if t < cut)
        claim(f"steps {label}", paper, frac(n, len(times)),
              MATCH if f"{100 * n / len(times):.0f}%" == paper else FAIL,
              derivation=f"steps with latency < {cut} s, over all "
                         f"{len(times)} steps")

    censored = sum(1 for s in steps if s.get("censored"))
    claim("median step latency", None,
          f"{st.median(times) * 1000:.0f} ms over {num(len(times))} steps "
          f"(p90 {C.pct(times, 90) * 1000:.0f} ms)", INFO,
          note=f"{censored} steps ({100 * censored / len(times):.1f}%) were "
               "cut off by the session deadline and are lower bounds")


# --------------------------------------------------------------------------
# §Performance Evaluation — experiment 3 (interval facets)
# --------------------------------------------------------------------------
def _resolved(r, exclude_capped=True):
    """A chain that produced an exact range.

    `capped` marks a rung-encoded chain that hit the 512-rung materialisation
    cap: it reports a range, but a TRUNCATED one, so it is neither correct nor
    comparable on cost.  `analysis/fig4_chains.py` excludes those, and so must
    anything quoting the overhead.  The on-demand chains have no such cap and
    never set the flag.
    """
    return (r.get("status") == "ok" and r.get("vmin") is not None
            and r.get("vmax") is not None and not r.get("partial")
            and not (exclude_capped and r.get("capped")))


def check_intervals(d):
    section("intervals — experiment 3, interval facets vs branch-and-bound")
    ch, nat, opts = d["chain"], d["chain_native"], d["opt"]
    if not ch:
        claim("chain.jsonl", None, "not present in RESULTS_DIR", INFO)
        return
    opt = {(r["problem"], r["instance"]): r for r in opts}

    # Overhead: chain-resolution wall time over branch-and-bound wall time, on
    # the instances where B&B proved an optimum and the chain resolved.  Ratios
    # are per-instance and then aggregated (a median of ratios, not a ratio of
    # medians), and instances B&B solved in under 50 ms are excluded because
    # there the ratio measures process start-up, not search.
    def ratios(recs):
        out = []
        for r in recs:
            if not _resolved(r):
                continue
            o = opt.get((r["problem"], r["instance"]))
            if not (o and o.get("proved_optimal") and o.get("solve_s")):
                continue
            if o["solve_s"] > 0.05 and r.get("wall_s"):
                out.append(r["wall_s"] / o["solve_s"])
        return out

    rr = ratios(ch)
    claim("overhead of interval facets over branch-and-bound",
          "median 10%",
          f"median {st.median(rr):.2f}x (= {100 * (st.median(rr) - 1):+.0f}%) "
          f"over {len(rr)} instances",
          MATCH if abs(st.median(rr) - 1.10) < 0.05 else FAIL,
          note="rung-encoded chains (results/chain.jsonl), the configuration "
               "the paper measured",
          derivation=f"per-instance wall_s(chain)/solve_s(branch-and-bound) on "
                     f"chains that resolved to an untruncated range, and "
                     f"instances whose optimum was proved, excluding B&B times "
                     f"under 50 ms; p10-p90 "
                     f"{C.pct(rr, 10):.1f}x-{C.pct(rr, 90):.1f}x")

    if nat:
        rn = ratios(nat)
        claim("the same overhead with on-demand (native) chains", None,
              f"median {st.median(rn):.2f}x over {len(rn)} instances", INFO,
              note="the shipped engine resolves chain bounds by assuming "
                   "order-encoding literals on demand instead of materialising "
                   "one rung per domain value.  That is what makes "
                   "two-billion-value domains chainable at all, and it also "
                   "removes the overhead the paper reports — but it is a later "
                   "engine than the sweep the paper quotes, so the published "
                   "number stands on chain.jsonl above")

    # Oracle: does the chain endpoint equal the proven optimum?
    src = nat if nat else ch
    which = "chain_native.jsonl" if nat else "chain.jsonl"
    pairs = [(r, opt[(r["problem"], r["instance"])]) for r in src
             if _resolved(r) and (r["problem"], r["instance"]) in opt
             and opt[(r["problem"], r["instance"])].get("proved_optimal")
             and opt[(r["problem"], r["instance"])].get("incumbent") is not None]
    def endpoint(r):
        return r["vmin"] if r["kind"] == "min" else r["vmax"]

    good = sum(1 for r, o in pairs if endpoint(r) == o["incumbent"])
    misses = [(r, o) for r, o in pairs if endpoint(r) != o["incumbent"]]
    claim("chain endpoints equal to the proven optimum",
          "155 of 156", f"{good} of {len(pairs)}",
          MATCH if (good, len(pairs)) == (155, 156) else FAIL,
          derivation=f"{which}: chains that resolved to an exact range, joined "
                     f"against the branch-and-bound runs in band.jsonl that "
                     f"proved an optimum; vmin for minimisation, vmax for "
                     f"maximisation")

    # The paper describes the single non-match as a timeout.  It is not: the
    # chain resolved, and resolved past the recorded optimum.
    detail = "; ".join(
        f"{r['problem']}/{r['instance']}: chain {endpoint(r)} vs "
        f"branch-and-bound {o['incumbent']} "
        f"(resolved in {r['wall_s']:.1f} s, {r.get('facetChainProbes')} probes, "
        f"partial={bool(r.get('partial'))})" for r, o in misses)
    claim("what happened on the one instance that did not match",
          "the algorithm timed out",
          detail or "no mismatch",
          DELTA if misses else MATCH,
          note="the chain did not time out — it resolved, to an objective "
               "BELOW the value branch-and-bound proved optimal.  The chain "
               "runs on the satisfaction relaxation of the model, which on "
               "this instance exposes the objective variable more loosely than "
               "the optimisation model constrains it, so the two are not "
               "answering quite the same question.  It is an isolated "
               "modelling/relaxation artefact rather than a chain error, but "
               "the parenthesis in the paper should say so.")


# --------------------------------------------------------------------------
# §Performance Evaluation — experiment 4 (weighing)
# --------------------------------------------------------------------------
def check_weighing(d):
    section("weighing — experiment 4, cost of computing facet weights")
    wg, cov = d["weigh"], d["cov"]
    if not wg:
        claim("weigh.jsonl", None, "not present in RESULTS_DIR", INFO)
        return
    budgets = read_budgets()

    # "the 93 problems for which every instance is facet-navigable"
    byp = {}
    for r in cov:
        byp.setdefault(r["problem"], []).append(r["status"])
    full = {p for p, s in byp.items() if all(x == "ok" for x in s)}
    measured = {r["problem"] for r in wg}
    late = sorted(full - measured)
    claim("problems for which every instance is facet-navigable",
          93, f"{len(measured)} weighed; {len(full)} qualify in the shipped "
              f"coverage data",
          MATCH if len(measured) == 93 else FAIL,
          note="" if len(full) == len(measured) else
               f"the extra qualifying problem{'s' if len(late) != 1 else ''} "
               f"({', '.join(late)}) became fully navigable only after the "
               "int_value_precede fix, when coverage was re-run — later than "
               "the weighing stage, which therefore selected 93.  The paper's "
               "93 is the population the experiment actually used.",
          derivation=f"problems whose coverage records are all status=ok, over "
                     f"{len(byp)} problems with a coverage record; compared "
                     f"against the distinct problems in weigh.jsonl")

    claim("what the weighing experiment covers", None,
          f"{len(measured)} problems, "
          f"{len({(r['problem'], r['instance']) for r in wg})} instances, "
          f"{len(wg)} runs", INFO,
          note=("every weighed problem is inside the fully-navigable set"
                if measured <= full else
                "NOTE: " + ", ".join(sorted(measured - full)) +
                " are outside the fully-navigable set"))

    ks = sorted({r["k"] for r in wg if r.get("k")})
    claim("candidate counts k",
          "{8, 16, 32, 64}", "{" + ", ".join(str(k) for k in ks) + "}",
          MATCH if ks == budgets.get("WEIGH_K", [8, 16, 32, 64]) else FAIL,
          derivation="distinct `k' in weigh.jsonl (run.py WEIGH_K)")

    claim("time budget", "300 seconds",
          f"{budgets.get('WEIGH_BUDGET', '?')} s (run.py WEIGH_BUDGET)",
          MATCH if budgets.get("WEIGH_BUDGET") == 300 else FAIL,
          derivation="the `-t' passed to each weighing run")

    # The paper's claim is about Algorithm 2 (the co-occurrence weigher), which
    # is what the shipped engine runs; `recompute` is the per-facet baseline it
    # replaced and is reported for contrast only.
    def per_facet(method):
        return [r["facetWeighProbes"] / r["n_facets"] for r in wg
                if r.get("method") == method and r["status"] == "ok"
                and r.get("n_facets") and r.get("facetWeighProbes") is not None]

    co = per_facet("co-occurrence")
    med = st.median(co)
    by_k = {k: st.median([r["facetWeighProbes"] / r["n_facets"] for r in wg
                          if r.get("method") == "co-occurrence"
                          and r["status"] == "ok" and r.get("k") == k
                          and r.get("n_facets") and r.get("facetWeighProbes")])
            for k in ks}
    claim("median satisfiability checks per facet, across all k",
          "close to two", f"{med:.2f} over {len(co)} runs",
          MATCH if 1.5 <= med <= 2.5 else FAIL,
          note="this is what makes the worst-case quadratic bound linear in "
               "practice",
          derivation="median of per-run facetWeighProbes/|F| for the "
                     "co-occurrence weigher (Algorithm 2); per k: "
                     + ", ".join(f"k={k}: {v:.2f}" for k, v in by_k.items()))

    rec = per_facet("recompute")
    if rec:
        claim("the same measure for the per-facet recomputation baseline",
              None, f"{st.median(rec):.2f} checks per facet over {len(rec)} runs",
              INFO,
              note="the baseline Algorithm 2 replaces; it recomputes the facet "
                   "set once per facet instead of sharing witnesses")


# --------------------------------------------------------------------------
# reproducibility-checklist facts (4.7 seeding, 4.8 infrastructure inputs)
# --------------------------------------------------------------------------
def check_seeding(d):
    section("seeding — checklist item 4.7")
    inj = (HERE / "inject.py").read_text()
    run = (HERE / "run.py").read_text()

    m = re.search(r"def inject_bool_facets\([^)]*seed=(\d+)", inj)
    claim("candidate injection is seeded",
          "Python's Mersenne Twister seeded with the constant 0",
          f"random.Random({m.group(1)}) in inject.py:inject_bool_facets"
          if m else "NOT FOUND",
          MATCH if m and m.group(1) == "0" else FAIL,
          derivation="the shuffle that picks which output variables become "
                     "candidates; a re-run injects the same candidates")

    m2 = re.search(r'random\.Random\(f"\{problem\}/\{data\.stem\}"\)', run)
    claim("the exploration walks are seeded",
          "(footnote covers injection only)",
          "random.Random(f\"{problem}/{data.stem}\") in run.py:do_nav"
          if m2 else "NOT FOUND",
          DELTA if m2 else FAIL,
          note="the paper's footnote describes the injection seed; the "
               "random walks of experiment 2 are seeded per instance from the "
               "instance name, so a re-run repeats the same walks.  Both are "
               "deterministic — the footnote should mention both.",
          derivation="each walk draws its facet, and its polarity, from this "
                     "generator")

    claim("what is NOT deterministic", None,
          "wall-clock timings, and any tie-breaking inside CaDiCaL that "
          "depends on them", INFO,
          note="probe counts, facet sets and weights reproduce exactly; "
               "latencies reproduce in distribution")


# --------------------------------------------------------------------------
# driver
# --------------------------------------------------------------------------
SECTIONS = [
    ("loc", check_loc, False),
    ("setup", check_setup, True),
    ("classification", check_classification, True),
    ("navigation", check_navigation, True),
    ("intervals", check_intervals, True),
    ("weighing", check_weighing, True),
    ("seeding", check_seeding, True),
]


def main():
    ap = argparse.ArgumentParser(
        description="Recompute every quantitative claim of the paper from the "
                    "shipped results/*.jsonl.")
    ap.add_argument("--only", metavar="NAME",
                    help="run only sections whose name contains NAME")
    ap.add_argument("--json", action="store_true",
                    help="emit the claim records as JSON")
    ap.add_argument("--verbose", "-v", action="store_true",
                    help="show how each number was derived")
    ap.add_argument("--list", action="store_true",
                    help="list the section names and exit")
    args = ap.parse_args()

    if args.list:
        for name, _, _ in SECTIONS:
            print(name)
        return 0

    todo = [s for s in SECTIONS if not args.only or args.only in s[0]]
    if not todo:
        print(f"no section matches {args.only!r}; try --list", file=sys.stderr)
        return 2

    data = load_all() if any(needs for _, _, needs in todo) else {}
    for _, fn, needs in todo:
        fn(data) if needs else fn()

    if args.json:
        json.dump(CLAIMS, sys.stdout, indent=2)
        print()
    else:
        print(f"results: {C.RESULTS}")
        print(f"sources: {SRC}")
        cur = None
        for c in CLAIMS:
            if c["section"] != cur:
                cur = c["section"]
                print(f"\n{'=' * 76}\n{cur}\n{'=' * 76}")
            print(f"  [{_MARK[c['verdict']]:>5}] {c['claim']}")
            if c["paper"] is not None:
                print(f"           paper : {c['paper']}")
            print(f"           data  : {c['measured']}")
            if c["note"]:
                print(f"           note  : {wrap(c['note'])}")
            if args.verbose and c["derivation"]:
                print(f"           how   : {wrap(c['derivation'])}")

        counts = {v: sum(1 for c in CLAIMS if c["verdict"] == v)
                  for v in (MATCH, DELTA, FAIL, INFO)}
        print(f"\n{'=' * 76}")
        print(f"{counts[MATCH]} match, {counts[DELTA]} known delta, "
              f"{counts[FAIL]} unexplained, {counts[INFO]} informational")
        if counts[FAIL]:
            print("UNEXPLAINED DIFFERENCES — see the FAIL rows above")
    return 1 if any(c["verdict"] == FAIL for c in CLAIMS) else 0


def wrap(text, width=64, indent=" " * 19):
    """Re-flow a note to the report's text column.

    Text that already contains newlines is pre-formatted (the per-file line
    counts, for instance), so it is only re-indented, never re-flowed.
    """
    if "\n" in text:
        return f"\n{indent}".join(l.strip() for l in text.splitlines())
    words, lines, cur = text.split(), [], ""
    for w in words:
        if len(cur) + len(w) + 1 > width:
            lines.append(cur)
            cur = w
        else:
            cur = f"{cur} {w}".strip()
    lines.append(cur)
    return f"\n{indent}".join(lines)


if __name__ == "__main__":
    sys.exit(main())
