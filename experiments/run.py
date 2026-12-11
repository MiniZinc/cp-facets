#!/usr/bin/env python3
"""Facet evaluation harness — unattended driver.

Design constraints: runs for hours without supervision, over ssh that comes and
goes. So every stage is
  * fault-isolated  - one bad model can never kill the run
  * incremental     - each record is flushed to JSONL as it completes
  * resumable       - re-running skips work already in the output
  * budgeted        - every subprocess has a timeout; the run has a wall clock

Stages run in priority order, so an interrupted run still yields the most
valuable results:
  coverage   E1  how much of the suite is facet-navigable at all
  band       E7  near-optimal-band exploration (the paper's setting)
  scaling    E2  classification cost vs |L|
  nav        E3  navigation-step latency (the interactivity claim)
  chain      E4  integer facets: probes vs rungs, vmin vs the optimum
  weigh      E5  weighing cost (opt-in, O(|F|^2))
  ablate     E6  what the accelerators buy: the classification and weighing
                 strategies, and the weighing method (scope with --problems)

Timed runs can be pinned one-per-physical-core (`TASKSET_CORES`, off by
default); the published run pinned them so that no two shared an SMT sibling.

Every path comes from `config.py` / `config.example.sh`. Re-running the sweep
needs a built solver, MiniZinc and the benchmark suite; *analysing* the shipped
measurements needs none of them — see `verify_claims.py` and `analysis/`.
"""
import argparse
import json
import os
import queue
import random
import re
import subprocess
import sys
import threading
import time
import traceback
from concurrent.futures import ProcessPoolExecutor, as_completed
from pathlib import Path

import benchmark_errata
import config
import inject

# Every path comes from config.py, which reads the environment with defaults
# that need no configuration in the layouts this ships in. See
# `config.example.sh` for the variables and the values the published run used.
HUUB = config.HUUB_BIN
GLIB = config.HUUB_MZN_LIB
MZN = config.MINIZINC_BIN
BENCH = config.BENCHMARKS_DIR
OUT = config.RESULTS_DIR
FZN = config.FZN_CACHE      # flatten cache, shared by every stage

# Cores to pin timed runs to, one job per core. The published run used the
# 5950X's physical cores (its even lanes, `TASKSET_CORES=0-31:2`), so that no
# two timed runs shared an SMT sibling. Empty is the default and means no
# pinning, which is what makes the harness runnable off Linux; it changes
# absolute latencies under load, not the shape of the distribution.
CORES = config.TASKSET_CORES

# Budgets, unchanged from the published run — every number in the paper is
# conditioned on these. Each names the experiment it belongs to.
FLATTEN_TIMEOUT = 300       # every stage: wall limit on `minizinc -c`
SOLVE_BUDGET = 300          # E7/band stage-1 optimisation budget
FACET_TIMEOUT = 120         # E1/E2/E4/E7: wall limit on a one-shot facet run
FACET_CAP = 60              # `-t` given to every facet run (the internal cap)
# A classification that hits the internal cap reports only what it proved and
# drops the undecided candidates, so its facet count is a LOWER BOUND, not a
# measurement. `mark_censoring` allows 5% slack against whichever cap applies.
SOLUTION_BUDGET = 30        # every stage: budget for the FIRST solution, which
                            # is what decides whether an instance is feasible at
                            # all (the paper's 423). Not to be confused with
                            # FACET_CAP above, which caps classification.
TOLERANCES = [0.0, 0.01, 0.05, 0.10, 0.25]   # E7/band: near-optimal tolerances
K_SWEEP = [8, 16, 32, 64, 128, 256]          # E2/scaling: candidate counts
# E3 navigation walks (plan §5): five independent walks of up to ten asserts,
# at the reference candidate count. NAV_K is a cap, not a requirement — an
# instance with fewer output variables simply gets fewer candidates, which is
# why this stage covers instances the k-sweep's k=32 rung never reached.
NAV_K = 32
NAV_WALKS = 5
NAV_DEPTH = 10
NAV_BUDGET = 600            # whole instance: 50 steps can be slow
# `huub facet -t` is a SESSION deadline, not a per-operation one: it is set once
# when the session starts, so the initial classification and every later step
# draw on the same budget. For the one-shot stages (`--list`, `--weights`) that
# is the same thing, but a walk of 50 steps is not — at `-t 60s` the session
# died mid-walk and every remaining `list` came back empty, which read as "the
# facet set collapsed" and silently truncated the walks (measured: instances
# whose init took 35-60s produced exactly one step per walk). So the nav session
# gets the whole instance budget, and the harness's own deadline stops the walk.
NAV_CAP = NAV_BUDGET
# The harness must never pre-empt the solver's own deadline: a read timeout
# below NAV_CAP kills the session mid-operation and the instance is recorded as
# a timeout with NO steps, which drops precisely the slowest instances out of
# the latency distribution. Sitting above NAV_CAP, the solver's deadline always
# fires first and the interrupted operation still reports what it cost — an
# honest ">=10s, not interactive" data point instead of a hole. This is a pure
# safety net for the solver overrunning `-t` (a known issue, up to ~2x).
NAV_READ_TIMEOUT = NAV_CAP + 60
WEIGH_K = [8, 16, 32, 64]   # E5 weighing sweep (64 finds the new ceiling)
# E5 is now an A/B: the shipped co-occurrence weigher against the per-facet
# recomputation it replaced, on the same injected instance at every k.
WEIGH_METHODS = ["co-occurrence", "recompute"]
WEIGH_BUDGET = 300          # E5 internal facet budget (weighing is O(|F|^2))
WEIGH_TIMEOUT = 360         # E5 wall timeout
# E6 ablations: what the accelerators buy. Every strategy reaches the same
# classification, so the comparison is purely probes and time — and the stage
# checks the facet sets really do agree, which makes it a correctness test too.
ABLATE_K = 32               # the reference candidate count, as in E2/E3
ABLATE_INIT = ["bundled", "per-candidate", "phased"]
ABLATE_WEIGH = ["phased", "per-candidate"]
ABLATE_METHOD = ["co-occurrence", "recompute"]
ABLATE_WEIGH_K = 8          # weighing is O(|F|^2); keep the ablation small
MAX_DATA_BYTES = 5 * 1024 * 1024


# ---------------------------------------------------------------- plumbing

def log(msg):
    ts = time.strftime("%H:%M:%S")
    print(f"[{ts}] {msg}", flush=True)


def run(cmd, timeout, core=None):
    """Run a command, never raising. Returns (rc, stdout, elapsed, timed_out).

    `core` is None unless TASKSET_CORES asked for pinning, in which case the
    command is wrapped in `taskset` (Linux only — config.py checks for it).
    """
    if core is not None:
        cmd = ["taskset", "-c", str(core)] + cmd
    t0 = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout + p.stderr, time.time() - t0, False
    except subprocess.TimeoutExpired:
        return -9, "", time.time() - t0, True
    except Exception as e:
        return -1, f"harness-error: {e}", time.time() - t0, False


class Sink:
    """Append-only JSONL that indexes both exact keys and the (problem,
    instance) pairs seen, so a resume skips completed work.

    A stage writes several records per instance under different key suffixes
    (scaling: one per k; band: opt + one per tolerance). Probing a guessed
    suffix is fragile — it silently failed for scaling and re-ran the whole
    stage. Because every stage writes all of an instance's records for a stage
    together (task() returns them atomically), the presence of *any* record for
    (problem, instance) means that instance is done. So resume keys off that.
    """

    def __init__(self, path):
        self.path = path
        self.done = set()
        self.instances = set()
        if path.exists():
            with open(path) as f:
                for line in f:
                    try:
                        r = json.loads(line)
                    except Exception:
                        continue
                    self.done.add(r.get("key"))
                    if "problem" in r and "instance" in r:
                        self.instances.add((r["problem"], r["instance"]))

    def has(self, key):
        return key in self.done

    def has_instance(self, problem, instance):
        return (problem, instance) in self.instances

    def put(self, rec):
        rec.setdefault("t", time.time())
        with open(self.path, "a") as f:
            f.write(json.dumps(rec) + "\n")
            f.flush()
            os.fsync(f.fileno())
        self.done.add(rec["key"])
        if "problem" in rec and "instance" in rec:
            self.instances.add((rec["problem"], rec["instance"]))


def stats_from(text):
    """Pull %%%mzn-stat blocks out of huub output."""
    out = {}
    for m in re.finditer(r"%%%mzn-stat: (\w+)=(.+)", text):
        k, v = m.group(1), m.group(2).strip().strip('"')
        try:
            out[k] = float(v) if "." in v or "e" in v.lower() else int(v)
        except ValueError:
            out[k] = v
    return out


def mark_censoring(rec, cap=FACET_CAP):
    """Flag a record whose classification was truncated by the internal cap.

    `huub facet -t` reports the candidates it proved and leaves the rest
    Undetermined, so a capped run looks exactly like a completed one apart from
    its elapsed time. Without this flag a truncated count reads as a
    measurement: capped runs with an EMPTY list were the whole reason 20
    instances looked like "no open facet", and capped runs with a PARTIAL list
    were the whole reason 32% of the band curves looked non-monotone.

    Sets `censored` (the count is a lower bound) and returns it. `cap` is the
    session budget the run was given — the nav stage uses a much larger one.
    """
    censored = (rec.get("facetTime") or 0) >= 0.95 * cap
    rec["censored"] = censored
    return censored


def stat_block(text, block):
    """Parse ONE %%%mzn-stat block (identified by blockType) into a dict.

    Needed because several blocks (facetInit, facetWeigh, facetStep) reuse the
    same generic keys (facetProbes, facetTime, ...), so a flat parse would let a
    later block clobber an earlier one's numbers.
    """
    m = re.search(r'blockType="' + re.escape(block) + r'"(.*?)%%%mzn-stat-end',
                  text, re.S)
    if not m:
        return {}
    d = {}
    for km in re.finditer(r"%%%mzn-stat: (\w+)=(.+)", m.group(1)):
        k, v = km.group(1), km.group(2).strip().strip('"')
        try:
            d[k] = float(v) if "." in v or "e" in v.lower() else int(v)
        except ValueError:
            d[k] = v
    return d


def facets_from(text):
    m = re.search(r"%%%mzn-facets: \[(.*)\]", text)
    if not m:
        return None
    body = m.group(1).strip()
    return [x.strip() for x in body.split(",")] if body else []


def weights_from(text):
    """The `label=true/false` weight entries from a `--weights` run.

    `--weights` prints the weight line in place of the facet line, so the
    weighing ablation compares these rather than `facets_from`'s labels.
    """
    m = re.search(r"%%%mzn-facet-weights: \[(.*)\]", text)
    if not m:
        return None
    body = m.group(1).strip()
    return [x.strip() for x in body.split(",")] if body else []


def chains_from(text):
    m = re.search(r"%%%mzn-facet-chains: \[(.*)\]", text)
    if not m:
        return None
    body = m.group(1).strip()
    return [x.strip() for x in body.split(",")] if body else []


# ---------------------------------------------------------------- selection

def curated_files(problem):
    """The problem's curated data files, size-sorted, oversized ones dropped.

    Factored out of `instances()` so `census.py` can label each selection
    (smallest / median / largest) against exactly the list the harness picked
    from, rather than re-deriving it and drifting.
    """
    d = BENCH / problem
    meta_p = d / "metadata.json"
    if not meta_p.exists():
        return []
    try:
        meta = json.loads(meta_p.read_text())
    except Exception:
        return []
    names = []
    for ch in meta.get("challenges", []):
        names.extend(ch.get("instances", []))
    # Metadata instance names are inconsistent across the suite: most are bare
    # (`bacp-1.json`), but some carry a Windows `data\` path prefix
    # (perfect_square, travelling-thief) and some lists include junk entries
    # (LICENSE, README, *.out). Normalise to the basename and require `.json`,
    # so a prefixed name resolves and non-instance entries are dropped.
    files = []
    seen = set()
    for raw in names:
        base = raw.replace("\\", "/").split("/")[-1]
        if not base.endswith(".json") or base in seen:
            continue
        seen.add(base)
        p = d / "data" / base
        if p.exists() and p.stat().st_size <= MAX_DATA_BYTES:
            files.append(p)
    files.sort(key=lambda p: p.stat().st_size)
    return files


# Which positions in that sorted list are kept, and what to call them.
SELECTION_ROLES = (("smallest", lambda n: 0),
                   ("median", lambda n: n // 2),
                   ("largest", lambda n: n - 1))


def instances(problem):
    """Smallest / median / largest curated instance, skipping oversized data."""
    files = curated_files(problem)
    if not files:
        return []
    picks = {files[pos(len(files))] for _, pos in SELECTION_ROLES}
    return sorted(picks, key=lambda p: p.stat().st_size)


def model_of(problem):
    ms = sorted((BENCH / problem).glob("*.mzn"))
    return ms[0] if ms else None


def kind_of(problem):
    """Optimisation direction from metadata.json, corrected for the suite's
    known metadata errors (see benchmark_errata.py)."""
    try:
        recorded = json.loads((BENCH / problem / "metadata.json").read_text()).get("kind")
    except Exception:
        recorded = None
    return benchmark_errata.kind(problem, recorded)


def all_problems():
    config.require("BENCHMARKS_DIR")
    return sorted(p.name for p in BENCH.iterdir() if (p / "metadata.json").exists())


# ---------------------------------------------------------------- flattening

def flatten(problem, data, core=None):
    """Flatten to Huub JSON FlatZinc, cached on disk. Returns (path, record)."""
    FZN.mkdir(parents=True, exist_ok=True)
    tag = f"{problem}__{data.stem}"
    out = FZN / f"{tag}.fzn.json"
    if out.exists() and out.stat().st_size > 0:
        return out, {"cached": True}
    model = model_of(problem)
    if not model:
        return None, {"error": "no model file"}
    cmd = [str(MZN), "-c", "--solver", "org.minizinc.mzn-fzn", "-G", str(GLIB),
           "--fzn-format", "json", "--output-fzn-to-file", str(out),
           str(model), "-d", str(data)]
    rc, txt, el, to = run(cmd, FLATTEN_TIMEOUT, core)
    if to:
        return None, {"error": "flatten-timeout", "flatten_s": el}
    if rc != 0 or not out.exists():
        if out.exists():
            out.unlink()
        return None, {"error": "flatten-failed", "detail": txt[-300:], "flatten_s": el}
    return out, {"flatten_s": el, "cached": False}


# ---------------------------------------------------------------- stages

def first_solution(path, core, budget=SOLUTION_BUDGET):
    """Any solution of the satisfaction relaxation of `path`.

    Returns `(solution, elapsed, timed_out, unsat)`. `unsat` distinguishes the
    two very different reasons the solution can be empty: the model has no
    solution at all (`=====UNSATISFIABLE=====`, a property of the benchmark)
    versus the budget ran out (a property of the solver). Conflating them made
    the coverage funnel's biggest drop unreadable.

    Coverage and value-guided injection only need *a* feasible point, and every
    stage converts to `satisfy` before exploring anyway. Solving the original
    optimisation model instead costs the whole budget on branch-and-bound: on
    accap/EchoSched that was 30 s versus 0.03-0.10 s for the identical purpose.
    Free search, since the model's programmed search targets optimisation.
    """
    try:
        d = inject.load(path)
    except Exception:
        return None, 0.0, False, False
    if d.get("solve", {}).get("method", "satisfy") == "satisfy":
        target = path
        tmp = None
    else:
        inject.to_satisfy(d)
        tmp = FZN / f"{path.stem}__sat.fzn.json"
        inject.save(d, tmp)
        target = tmp
    rc, txt, el, to = run([str(HUUB), str(target), "-f",
                           "--time-limit", f"{budget}s"], budget + 30, core)
    if tmp is not None:
        tmp.unlink(missing_ok=True)
    return inject.parse_solution(txt), el, to, "=====UNSATISFIABLE=====" in txt


def do_coverage(problem, data, core):
    """E1: does it flatten, inject, and classify at all?"""
    key = f"cov|{problem}|{data.stem}"
    rec = {"key": key, "stage": "coverage", "problem": problem,
           "instance": data.stem, "kind": kind_of(problem)}
    path, finfo = flatten(problem, data, core)
    rec.update(finfo)
    if not path:
        rec["status"] = finfo.get("error", "flatten-failed")
        return rec
    try:
        d = inject.load(path)
    except Exception as e:
        rec["status"] = "unreadable-fzn"
        rec["detail"] = str(e)[:200]
        return rec
    rec["n_vars"] = len(d.get("variables", {}))
    rec["n_constraints"] = len(d.get("constraints", []))
    rec["n_output"] = len(inject.output_entries(d))
    if rec["n_output"] == 0:
        rec["status"] = "no-output-vars"
        return rec
    # A solution both proves feasibility and supplies solution-guided values.
    # Solve the *satisfaction* relaxation: facets explore a feasible region, so
    # any solution will do, and asking the optimisation model instead makes it
    # run branch-and-bound to the time limit for a solution it already had.
    sol, el, to, unsat = first_solution(path, core)
    rec["solve_s"] = el
    rec["has_solution"] = bool(sol)
    rec["unsat"] = unsat
    if not sol:
        # Three different things, kept apart: the model has no solution, the
        # solver ran out of its own budget, or the harness killed it.
        rec["status"] = ("unsat" if unsat
                         else "solve-timeout" if to
                         else "no-solution")
        return rec
    inject.to_satisfy(d)
    n, nb, ni = inject.inject_bool_facets(d, 32, solution=sol)
    rec["injected"] = n
    if n == 0:
        rec["status"] = "no-candidates"
        return rec
    tmp = FZN / f"{problem}__{data.stem}__cov.fzn.json"
    inject.save(d, tmp)
    rc, txt, el, to = run([str(HUUB), "facet", str(tmp), "--list", "--statistics",
                           "-f", "-t", f"{FACET_CAP}s"], FACET_TIMEOUT, core)
    tmp.unlink(missing_ok=True)
    rec["facet_s"] = el
    if to:
        rec["status"] = "facet-timeout"
        return rec
    f = facets_from(txt)
    if f is None:
        rec["status"] = "facet-failed"
        rec["detail"] = txt[-300:]
        return rec
    rec.update(stats_from(txt))
    rec["n_facets"] = len(f)
    # An empty list means two very different things: genuinely no open
    # candidates, or the internal time limit cut classification short and left
    # everything Undetermined. Conflating them would understate coverage. A
    # NON-empty capped list is a third thing again — a lower bound, flagged by
    # `censored` so the analysis can exclude it from any count it trusts.
    hit_limit = mark_censoring(rec)
    if f:
        rec["status"] = "ok"
    elif hit_limit:
        rec["status"] = "facet-timelimit"
    else:
        rec["status"] = "no-facets"
    return rec


def do_scaling(problem, data, core):
    """E2: classification cost vs |L|.

    E3's navigation walk used to hang off this stage's k=32 rung; it is now the
    separate `nav` stage below, which can be re-run on its own and does a
    proper randomised walk. The old inline walk's records live on in
    `scaling.jsonl` under `stage=nav`.
    """
    out = []
    path, _ = flatten(problem, data, core)
    if not path:
        return out
    try:
        base = inject.load(path)
    except Exception:
        return out
    sol, _, _, _ = first_solution(path, core)
    if not sol:
        return out
    navail = len(inject.output_entries(base))
    for k in K_SWEEP:
        if k > max(navail, 8):
            break
        key = f"scale|{problem}|{data.stem}|{k}"
        rec = {"key": key, "stage": "scaling", "problem": problem,
               "instance": data.stem, "k": k}
        d = inject.load(path)
        inject.to_satisfy(d)
        n, nb, ni = inject.inject_bool_facets(d, k, solution=sol)
        rec["injected"] = n
        if n == 0:
            rec["status"] = "no-candidates"
            out.append(rec)
            continue
        tmp = FZN / f"{problem}__{data.stem}__k{k}.fzn.json"
        inject.save(d, tmp)
        rc, txt, el, to = run([str(HUUB), "facet", str(tmp), "--list",
                               "--statistics", "-f", "-t", f"{FACET_CAP}s"],
                              FACET_TIMEOUT, core)
        tmp.unlink(missing_ok=True)
        rec["wall_s"] = el
        rec["status"] = "timeout" if to else "ok"
        rec.update(stats_from(txt))
        f = facets_from(txt)
        rec["n_facets"] = len(f) if f is not None else None
        mark_censoring(rec)
        out.append(rec)
    return out


class Repl:
    """A live `huub facet` REPL, driven one command at a time.

    E3 needs the facet asserted at each step to be chosen from the facets that
    are open *at that step*, which a pre-written script cannot know: the set
    shrinks after every assertion. So the walk runs interactively — send a
    command, read its output, decide the next one.

    Reading is line-based off a background thread, because the prompt is
    written without a trailing newline and a plain `readline` would block on
    it. `until` consumes lines up to (and including) the first one matching a
    predicate, so leftovers stay queued for the next command.
    """

    def __init__(self, cmd, core=None):
        if core is not None:
            cmd = ["taskset", "-c", str(core)] + cmd
        self.proc = subprocess.Popen(
            cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT, text=True, bufsize=1)
        self.lines = queue.Queue()
        self.reader = threading.Thread(target=self._pump, daemon=True)
        self.reader.start()

    def _pump(self):
        for line in self.proc.stdout:
            self.lines.put(line.rstrip("\n"))
        self.lines.put(None)          # EOF sentinel

    def send(self, command):
        self.proc.stdin.write(command + "\n")
        self.proc.stdin.flush()

    def until(self, pred, timeout):
        """Collect lines until one satisfies `pred`. Raises on timeout/EOF."""
        got = []
        deadline = time.time() + timeout
        while True:
            left = deadline - time.time()
            if left <= 0:
                raise TimeoutError(f"no matching line in {timeout}s")
            try:
                line = self.lines.get(timeout=left)
            except queue.Empty:
                # The normal timeout path: the solver is still working on the
                # command. Reported as a timeout, not as a harness error.
                raise TimeoutError(f"no matching line in {timeout}s") from None
            if line is None:
                raise EOFError("the solver exited")
            got.append(line)
            if pred(line):
                return got

    def close(self):
        try:
            self.send("quit")
            self.proc.wait(timeout=10)
        except Exception:
            self.proc.kill()
        finally:
            try:
                self.proc.stdin.close()
            except Exception:
                pass


# A `list` ends with the machine-readable facet line; a solving command ends
# with the close of its statistics block; a rejected one says so instead.
def _is_facet_line(line):
    return "%%%mzn-facets:" in line


def _ends_step(line):
    return "%%%mzn-stat-end" in line or "is not a current facet" in line


def open_facets(repl, timeout):
    """The indices open right now, from a `list` (which does no solving)."""
    repl.send("list")
    lines = repl.until(_is_facet_line, timeout)
    return [int(m.group(1)) for line in lines
            for m in [re.match(r"\s*(?:facet>\s*)?\[(\d+)\]", line)] if m]


def do_nav(problem, data, core):
    """E3: navigation-step latency — the interactivity claim.

    Per instance: inject NAV_K candidates, then walk NAV_WALKS independent
    random paths of up to NAV_DEPTH assertions, each step asserting a facet
    drawn uniformly from the ones open at that point, to a polarity drawn
    uniformly too. Between walks the stack is `reset`, which is a cache pop and
    costs no solving, so the walks share one classification and one solver.

    Recording every step's `facetSteps` counter alongside its cost makes a
    duplicate stats block detectable in the data rather than by inference.
    """
    key = f"nav|{problem}|{data.stem}"
    rec = {"key": key, "stage": "nav", "problem": problem,
           "instance": data.stem, "k": NAV_K,
           "walks_planned": NAV_WALKS, "depth_planned": NAV_DEPTH}
    path, _ = flatten(problem, data, core)
    if not path:
        rec["status"] = "no-fzn"
        return [rec]
    sol, _, _, unsat = first_solution(path, core)
    if not sol:
        rec["status"] = "unsat" if unsat else "no-solution"
        return [rec]
    d = inject.load(path)
    inject.to_satisfy(d)
    n, _, _ = inject.inject_bool_facets(d, NAV_K, solution=sol)
    rec["injected"] = n
    if n == 0:
        rec["status"] = "no-candidates"
        return [rec]
    tmp = FZN / f"{problem}__{data.stem}__nav.fzn.json"
    inject.save(d, tmp)

    # Seeded off the instance name, so a re-run walks the same paths.
    rng = random.Random(f"{problem}/{data.stem}")
    deadline = time.time() + NAV_BUDGET
    walks = []
    try:
        repl = Repl([str(HUUB), "facet", str(tmp), "--statistics", "-f",
                     "-t", f"{NAV_CAP}s"], core)
    except Exception as e:
        rec["status"] = "start-failed"
        rec["detail"] = str(e)[:200]
        tmp.unlink(missing_ok=True)
        return [rec]
    try:
        init = repl.until(lambda l: "%%%mzn-stat-end" in l, NAV_READ_TIMEOUT)
        rec.update(stats_from("\n".join(init)))
        rec["n_facets"] = rec.get("facetCount")
        # A capped initial classification leaves candidates Undetermined, so
        # the walk explores a subset of the real facet set.
        mark_censoring(rec, NAV_CAP)
        # The session's `-t` budget is shared by the classification and every
        # step, so track what is left as the walks proceed.
        session_used = rec.get("facetTime") or 0
        for walk in range(NAV_WALKS):
            steps = []
            for _ in range(NAV_DEPTH):
                if time.time() > deadline:
                    rec.setdefault("status", "budget")
                    break
                facets = open_facets(repl, NAV_READ_TIMEOUT)
                if not facets:
                    break
                index = rng.choice(facets)
                value = rng.choice([True, False])
                repl.send(f"assert {index} {str(value).lower()}")
                out = repl.until(_ends_step, NAV_READ_TIMEOUT)
                if any("is not a current facet" in l for l in out):
                    # Cannot happen by construction (the index came from the
                    # current list); recorded rather than silently skipped.
                    rec["rejected"] = rec.get("rejected", 0) + 1
                    break
                block = stats_from("\n".join(out))
                # A step that ran the session budget dry was interrupted, so
                # its latency is a LOWER bound and the facet set it leaves is
                # Undetermined rather than collapsed. Flag it: the walk ends
                # here either way, but the analysis must not read the number as
                # a completed step.
                session_used += block.get("facetTime") or 0
                steps.append({
                    "probes": block.get("facetProbes"),
                    "time": block.get("facetTime"),
                    "conflicts": block.get("facetConflicts"),
                    "n_facets": block.get("facetCount"),
                    "depth": block.get("facetStackDepth"),
                    "session_steps": block.get("facetSteps"),
                    "index": index, "value": value,
                    "censored": session_used >= 0.95 * NAV_CAP,
                })
            walks.append(steps)
            if rec.get("status") == "budget":
                break
            if walk + 1 < NAV_WALKS:
                repl.send("reset")      # a cache pop; no solving
    except (TimeoutError, EOFError) as e:
        rec["status"] = "step-timeout" if isinstance(e, TimeoutError) else "died"
        rec["detail"] = str(e)[:200]
    except Exception as e:
        rec["status"] = "error"
        rec["detail"] = str(e)[:200]
    finally:
        repl.close()
        tmp.unlink(missing_ok=True)

    rec["walks"] = walks
    rec["n_steps"] = sum(len(w) for w in walks)
    rec.setdefault("status", "ok" if rec["n_steps"] else "no-steps")
    return [rec]


def do_ablate(problem, data, core):
    """E6: do the accelerators earn their keep?

    Classification at k=32 under each initial strategy, and weighing at k=8
    under each weighing strategy. The strategies are result-identical by
    construction, so the record carries the facet list's fingerprint and the
    analysis can assert they agreed — an ablation that doubles as a
    cross-strategy correctness check.

    Secondary in the plan, and the whole-suite cost is a few hours per
    strategy, so scope it with `--problems` rather than running it over all
    178.
    """
    out = []
    path, _ = flatten(problem, data, core)
    if not path:
        return out
    sol, _, _, _ = first_solution(path, core)
    if not sol:
        return out

    # `weighing` selects the budget, the statistics block and the output line;
    # both weighing phases vary a different knob of the same operation.
    for phase, weighing, k, options, flag, extra in [
        ("classify", False, ABLATE_K, ABLATE_INIT, "--strategy", []),
        # `--weigh-strategy` is consulted ONLY by the recompute weigher
        # (session.rs: Strategies::weigh), so the method must be pinned or this
        # phase compares two settings that do nothing.
        ("weigh", True, ABLATE_WEIGH_K, ABLATE_WEIGH,
         "--weigh-strategy", ["--weights", "--weigh-method", "recompute"]),
        ("weigh-method", True, ABLATE_WEIGH_K, ABLATE_METHOD,
         "--weigh-method", ["--weights"]),
    ]:
        d = inject.load(path)
        inject.to_satisfy(d)
        n, _, _ = inject.inject_bool_facets(d, k, solution=sol)
        if n == 0:
            continue
        tmp = FZN / f"{problem}__{data.stem}__abl{k}.fzn.json"
        inject.save(d, tmp)
        budget = WEIGH_BUDGET if weighing else FACET_CAP
        for strategy in options:
            key = f"abl|{problem}|{data.stem}|{phase}|{strategy}"
            rec = {"key": key, "stage": "ablate", "problem": problem,
                   "instance": data.stem, "phase": phase, "k": k,
                   "strategy": strategy, "injected": n}
            rc, txt, el, to = run(
                [str(HUUB), "facet", str(tmp), "--list", "--statistics", "-f",
                 "-t", f"{budget}s", flag, strategy] + extra,
                WEIGH_TIMEOUT if weighing else FACET_TIMEOUT, core)
            rec["wall_s"] = el
            block = stat_block(txt, "facetWeigh" if weighing else "facetInit")
            rec.update(block)
            # `--weights` prints the weight line instead of the facet line.
            f = weights_from(txt) if weighing else facets_from(txt)
            rec["n_facets"] = len(f) if f is not None else None
            # The result must not depend on the strategy; store it so the
            # analysis can compare across strategies rather than trust it.
            rec["facets"] = f
            mark_censoring(rec)
            rec["status"] = ("timeout" if to
                             else "failed" if f is None
                             else "ok")
            out.append(rec)
        tmp.unlink(missing_ok=True)
    return out


def do_band(problem, data, core):
    """E7: optimise under a budget, then explore facets in a near-optimal band."""
    out = []
    kind = kind_of(problem)
    if kind not in ("min", "max"):
        return out
    path, _ = flatten(problem, data, core)
    if not path:
        return out

    # Stage 1: optimise under a budget. The objective is force-exposed in the
    # output first, since 37% of the suite's optimisation models do not list it
    # and the incumbent would otherwise read as absent.
    okey = f"opt|{problem}|{data.stem}"
    dopt = inject.load(path)
    # The flattened model's own solve method is authoritative: the band's
    # constraint sense comes from it (inject_objective_band), so its bound must
    # too, or the two end up on opposite sides of the optimum.
    method = dopt.get("solve", {}).get("method")
    if method in ("minimize", "maximize"):
        kind = "min" if method == "minimize" else "max"
    objvar = inject.expose_objective(dopt)
    if objvar is None:
        out.append({"key": okey, "stage": "optimise", "problem": problem,
                    "instance": data.stem, "kind": kind,
                    "status": "no-objective-var"})
        return out
    optp = FZN / f"{problem}__{data.stem}__obj.fzn.json"
    inject.save(dopt, optp)
    rc, txt, el, to = run([str(HUUB), str(optp), "-f", "--time-limit", f"{SOLVE_BUDGET}s"],
                          SOLVE_BUDGET + 60, core)
    optp.unlink(missing_ok=True)
    m = re.findall(re.escape(objvar) + r"\s*=\s*(-?\d+)", txt)
    inc = int(m[-1]) if m else None
    proved = "==========" in txt
    sol = inject.parse_solution(txt)
    out.append({"key": okey, "stage": "optimise", "problem": problem,
                "instance": data.stem, "kind": kind, "incumbent": inc,
                "objective_var": objvar, "n_incumbents": len(m),
                "proved_optimal": proved, "solve_s": el,
                "status": "ok" if inc is not None else "no-solution"})
    if inc is None:
        return out

    for tol in TOLERANCES:
        key = f"band|{problem}|{data.stem}|{tol}"
        rec = {"key": key, "stage": "band", "problem": problem,
               "instance": data.stem, "kind": kind, "tolerance": tol,
               "incumbent": inc, "proved_optimal": proved}
        # Band outward from the incumbent in the direction that relaxes it.
        if kind == "min":
            bound = inc + max(1, abs(inc)) * tol if tol else inc
        else:
            bound = inc - max(1, abs(inc)) * tol if tol else inc
        bound = int(round(bound))
        rec["bound"] = bound
        d = inject.load(path)
        binfo = inject.inject_objective_band(d, bound)
        if not binfo:
            rec["status"] = "no-objective"
            out.append(rec)
            continue
        rec["sense"] = binfo["sense"]
        inject.to_satisfy(d)
        n, nb, ni = inject.inject_bool_facets(d, 32, solution=sol)
        rec["injected"] = n
        if n == 0:
            rec["status"] = "no-candidates"
            out.append(rec)
            continue
        tmp = FZN / f"{problem}__{data.stem}__band{tol}.fzn.json"
        inject.save(d, tmp)
        rc, txt, el, to = run([str(HUUB), "facet", str(tmp), "--list",
                               "--statistics", "-f", "-t", f"{FACET_CAP}s"],
                              FACET_TIMEOUT, core)
        tmp.unlink(missing_ok=True)
        rec["wall_s"] = el
        rec.update(stats_from(txt))
        f = facets_from(txt)
        rec["n_facets"] = len(f) if f is not None else None
        # Same censoring split as do_coverage: a capped run is not a
        # measurement of how much freedom the band leaves.
        hit_limit = mark_censoring(rec)
        if to:
            rec["status"] = "timeout"
        elif f is None:
            rec["status"] = "failed"
            rec["detail"] = txt[-200:]
        elif "The model is infeasible" in txt:
            rec["status"] = "band-infeasible"
        elif hit_limit and not f:
            rec["status"] = "facet-timelimit"
        else:
            rec["status"] = "ok"
        out.append(rec)
    return out


def do_chain(problem, data, core):
    """E4: objective chain — probes vs rungs, and vmin against the optimum."""
    key = f"chain|{problem}|{data.stem}"
    kind = kind_of(problem)
    if kind not in ("min", "max"):
        return []
    rec = {"key": key, "stage": "chain", "problem": problem,
           "instance": data.stem, "kind": kind}
    path, _ = flatten(problem, data, core)
    if not path:
        rec["status"] = "no-fzn"
        return [rec]
    d = inject.load(path)
    info = inject.inject_objective_chain(d)
    if not info:
        rec["status"] = "no-chainable-objective"
        return [rec]
    rec.update(info)
    inject.to_satisfy(d)
    tmp = FZN / f"{problem}__{data.stem}__chain.fzn.json"
    inject.save(d, tmp)
    rc, txt, el, to = run([str(HUUB), "facet", str(tmp), "--list", "--statistics",
                           "-f", "-t", "60s"], FACET_TIMEOUT, core)
    tmp.unlink(missing_ok=True)
    rec["wall_s"] = el
    rec.update(stats_from(txt))
    ch = chains_from(txt)
    rec["chain_line"] = ch[0] if ch else None
    m = re.search(r"brave range \[(-?\d+), (-?\d+)\]", txt)
    if m:
        rec["vmin"], rec["vmax"] = int(m.group(1)), int(m.group(2))
    rec["partial"] = bool(ch and ch[0].endswith("?"))
    rec["status"] = "timeout" if to else ("ok" if ch else "failed")
    return [rec]


def do_weigh(problem, data, core):
    """E5: cost of weighing all facets at k in {8,16,32}.

    Weighing is the opt-in O(|F|^2) operation; this records classification cost
    and weighing cost separately (they share one solver run) so Table 3 can show
    where weighing becomes impractical while classification stays interactive.
    """
    out = []
    path, _ = flatten(problem, data, core)
    if not path:
        return out
    try:
        base = inject.load(path)
    except Exception:
        return out
    sol, _, _, _ = first_solution(path, core)
    if not sol:
        return out
    navail = len(inject.output_entries(base))
    for k in WEIGH_K:
        if k > max(navail, 8):
            break
        d = inject.load(path)
        inject.to_satisfy(d)
        n, nb, ni = inject.inject_bool_facets(d, k, solution=sol)
        if n == 0:
            out.append({"key": f"weigh|{problem}|{data.stem}|{k}|none",
                        "stage": "weigh", "problem": problem,
                        "instance": data.stem, "k": k,
                        "injected": 0, "status": "no-candidates"})
            continue
        tmp = FZN / f"{problem}__{data.stem}__w{k}.fzn.json"
        inject.save(d, tmp)
        # Both weighing methods on the SAME injected instance, so the pair is
        # comparable probe for probe. They are result-identical by
        # construction, and the emitted weight line is recorded so the analysis
        # can verify that at scale rather than assume it.
        for method in WEIGH_METHODS:
            key = f"weigh|{problem}|{data.stem}|{k}|{method}"
            rec = {"key": key, "stage": "weigh", "problem": problem,
                   "instance": data.stem, "k": k, "method": method,
                   "injected": n}
            rc, txt, el, to = run([str(HUUB), "facet", str(tmp), "--list",
                                   "--weights", "--statistics", "-f",
                                   "--weigh-method", method,
                                   "-t", f"{WEIGH_BUDGET}s"],
                                  WEIGH_TIMEOUT, core)
            rec["wall_s"] = el
            init = stat_block(txt, "facetInit")
            wg = stat_block(txt, "facetWeigh")
            rec["facetInitProbes"] = init.get("facetProbes")
            rec["facetInitTime"] = init.get("facetTime")
            rec["facetWeighProbes"] = wg.get("facetProbes")
            rec["facetWeighTime"] = wg.get("facetTime")
            rec["facetWeighConflicts"] = wg.get("facetConflicts")
            f = facets_from(txt)
            rec["n_facets"] = len(f) if f is not None else init.get("facetCount")
            rec["weights"] = weights_from(txt)
            # The weigh budget is the session budget, shared with the initial
            # classification, so a capped run reports partial weights (`?`).
            # Flag from `facetWeighTime`: these records carry no `facetTime`,
            # which is the field mark_censoring reads.
            rec["censored"] = ((rec.get("facetWeighTime") or 0)
                               + (rec.get("facetInitTime") or 0)) >= 0.95 * WEIGH_BUDGET
            if to:
                rec["status"] = "timeout"
            elif not wg:
                rec["status"] = "no-weigh"
                rec["detail"] = txt[-200:]
            else:
                rec["status"] = "ok"
            out.append(rec)
        tmp.unlink(missing_ok=True)
    return out


STAGES = {
    "coverage": (do_coverage, "cov"),
    "band": (do_band, "band"),
    "scaling": (do_scaling, "scale"),
    "nav": (do_nav, "nav"),
    "chain": (do_chain, "chain"),
    "weigh": (do_weigh, "weigh"),
    "ablate": (do_ablate, "abl"),
}


def task(args):
    stage, problem, data_s, core = args
    data = Path(data_s)
    fn, prefix = STAGES[stage]
    try:
        r = fn(problem, data, core)
        recs = r if isinstance(r, list) else [r]
    except Exception:
        recs = [{"key": f"{stage}|{problem}|{data.stem}|ERR", "stage": stage,
                 "problem": problem, "instance": data.stem, "status": "harness-error",
                 "detail": traceback.format_exc()[-500:]}]
    # Guarantee at least one record per instance, so resume can tell "ran but
    # produced nothing" (no solution, flatten failed) from "not yet run". Without
    # this such instances re-run on every resume.
    if not recs:
        recs = [{"key": f"{prefix}|{problem}|{data.stem}|EMPTY", "stage": stage,
                 "problem": problem, "instance": data.stem, "status": "skipped-empty"}]
    return recs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--stages", default="coverage,band,scaling,chain")
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--hours", type=float, default=11.0)
    ap.add_argument("--problems", default="")
    ap.add_argument("--force", default="",
                    help="explicit problem:instance_stem pairs to run, "
                         "bypassing the size cap and normal selection")
    a = ap.parse_args()

    # Fail by name, before any work, if the tree is not configured to run the
    # sweep. The analysis path needs none of this — see config.py.
    config.require("HUUB_BIN", "HUUB_MZN_LIB", "MINIZINC_BIN", "BENCHMARKS_DIR")

    OUT.mkdir(parents=True, exist_ok=True)
    FZN.mkdir(parents=True, exist_ok=True)
    deadline = time.time() + a.hours * 3600

    # Forced pairs bypass instances() entirely (used to pull in the >5MB
    # instances the cap normally drops), resolving each stem to its data file.
    forced = []
    for spec in (s.strip() for s in a.force.split(",") if s.strip()):
        prob, _, stem = spec.partition(":")
        dp = BENCH / prob / "data" / f"{stem}.json"
        if dp.exists():
            forced.append((prob, dp))
        else:
            log(f"forced pair not found on disk, skipping: {spec}")

    probs = [p.strip() for p in a.problems.split(",") if p.strip()] or all_problems()
    log(f"harness start: {len(probs)} problems, {len(forced)} forced, "
        f"workers={a.workers}, budget={a.hours}h, stages={a.stages}")

    for stage in a.stages.split(","):
        stage = stage.strip()
        if stage not in STAGES:
            continue
        sink = Sink(OUT / f"{stage}.jsonl")
        jobs = []
        selected = [(p, d) for p in probs for d in instances(p)]
        # Forced pairs are additive and deduped against normal selection.
        for p, d in forced:
            if (p, d) not in selected:
                selected.append((p, d))
        for p, data in selected:
            # band and chain only apply to optimisation problems; do_band /
            # do_chain no-op on satisfaction problems and write no record, so
            # they would otherwise be re-queued on every resume. Skip them at
            # job-generation time so the queue reflects real work.
            if stage in ("band", "chain") and kind_of(p) not in ("min", "max"):
                continue
            # Suffix-agnostic resume: any record for (problem, instance) in this
            # stage's sink means it is done.
            if sink.has_instance(p, data.stem):
                continue
            core = CORES[len(jobs) % len(CORES)] if CORES else None
            jobs.append((stage, p, str(data), core))
        log(f"stage {stage}: {len(jobs)} jobs queued")
        if not jobs:
            continue
        done = 0
        with ProcessPoolExecutor(max_workers=a.workers) as ex:
            futs = {ex.submit(task, j): j for j in jobs}
            for fut in as_completed(futs):
                done += 1
                try:
                    for rec in fut.result():
                        sink.put(rec)
                except Exception:
                    log(f"future failed: {traceback.format_exc()[-300:]}")
                if done % 10 == 0 or done == len(jobs):
                    left = (deadline - time.time()) / 3600
                    log(f"  {stage}: {done}/{len(jobs)}  ({left:.1f}h budget left)")
                    (OUT / "progress.txt").write_text(
                        f"stage={stage} {done}/{len(jobs)} "
                        f"budget_left={left:.1f}h at {time.strftime('%H:%M:%S')}\n")
                if time.time() > deadline:
                    log(f"WALL-CLOCK BUDGET REACHED - stopping in stage {stage}")
                    for f2 in futs:
                        f2.cancel()
                    break
        log(f"stage {stage} complete")
        if time.time() > deadline:
            break
    log("harness done")
    (OUT / "progress.txt").write_text(f"DONE at {time.strftime('%H:%M:%S')}\n")


if __name__ == "__main__":
    main()
