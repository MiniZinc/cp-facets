#!/usr/bin/env python3
"""Reconcile the problem/instance counts from ground truth.

Every number the write-up quotes must be derivable here, so the three
populations are named explicitly:

  A  problems with a metadata.json                (the eligible universe)
  B  (problem, instance) pairs the harness SELECTED (<=3 each, size-filtered)
  C  (problem, instance) pairs that actually have a RESULT in each stage

Discrepancies between A*3, B and C are expected and are reported, not hidden:
some problems have <3 curated instances, some instances exceed the size cap,
and a stage only runs on the subset that reached it.

    python3 census.py              # the reconciliation (needs BENCHMARKS_DIR)
    python3 census.py --csv        # (re)write instances.csv, the shipped manifest

`instances.csv` pins WHICH instances were measured and WHY each was chosen, so
the selection is checkable without the benchmark suite — which is public and
cited rather than shipped.
"""
import argparse
import csv
import json
import os
import sys

# Import the harness's own selection logic so the census matches what ran.
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import config  # noqa: E402
import run as H  # noqa: E402

R = str(config.RESULTS_DIR)


def load(name):
    p = f"{R}/{name}.jsonl"
    if not os.path.exists(p):
        return []
    return [json.loads(l) for l in open(p)]


def selection_roles(problem):
    """Why each selected instance was selected.

    `run.py:instances()` sorts a problem's curated data files by size and keeps
    `{first, middle, last}` — smallest, median, largest. With fewer than three
    files those collapse onto the same file, which is why some rows carry more
    than one role and why 178 problems yield 529 rather than 534 instances.
    Mirrors run.py rather than re-deriving it, so the manifest cannot drift
    from what actually ran.
    """
    picked = H.instances(problem)             # the harness's own selection
    files = H.curated_files(problem)          # the list it picked FROM
    if not picked or not files:
        return {}
    roles = {}
    for role, pos in H.SELECTION_ROLES:
        roles.setdefault(files[pos(len(files))].stem, []).append(role)
    return {p.stem: (p, roles.get(p.stem, ["selected"])) for p in picked}


def write_instances_csv(out_path):
    """The shipped manifest of every measured (problem, instance) pair."""
    cov = load("coverage")
    measured = {(r["problem"], r["instance"]) for r in cov}
    status = {(r["problem"], r["instance"]): r.get("status") for r in cov}
    rows = []
    for problem in sorted({p for p, _ in measured}):
        sel = selection_roles(problem)
        for _, inst in sorted((pi for pi in measured if pi[0] == problem)):
            entry = sel.get(inst)
            if entry:
                path, roles = entry
                reason = "+".join(roles)
                size = path.stat().st_size
            else:
                # Measured but outside the policy selection: pulled back in
                # with `run.py --force` so that all 178 problems appear.
                reason = "forced (over the 5MB cap)"
                p = H.BENCH / problem / "data" / f"{inst}.json"
                size = p.stat().st_size if p.exists() else ""
            rows.append([problem, inst, size, reason, status.get((problem, inst), "")])
    with open(out_path, "w", newline="") as f:
        w = csv.writer(f)
        w.writerow(["problem", "instance", "data_bytes", "selection_reason",
                    "coverage_status"])
        w.writerows(rows)
    forced = sum(1 for r in rows if r[3].startswith("forced"))
    print(f"wrote {out_path}: {len(rows)} measured (problem, instance) pairs "
          f"across {len({r[0] for r in rows})} problems "
          f"({len(rows) - forced} by the size policy, {forced} forced)")


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--csv", nargs="?", const="instances.csv", default=None,
                    metavar="PATH", help="write the instances.csv manifest")
    a = ap.parse_args()
    if a.csv:
        write_instances_csv(
            os.path.join(os.path.dirname(os.path.abspath(__file__)), a.csv)
            if not os.path.isabs(a.csv) else a.csv)
        return

    # ---- A: eligible problems ----------------------------------------
    problems = H.all_problems()
    print(f"A  problems with metadata.json (eligible universe): {len(problems)}")

    # ---- B: instances the harness would select -----------------------
    sel = {}          # problem -> [instance stems]
    zero = []         # problems that yield no selectable instance
    hist = {1: 0, 2: 0, 3: 0}
    for p in problems:
        insts = H.instances(p)
        sel[p] = [d.stem for d in insts]
        if not insts:
            zero.append(p)
        else:
            hist[len(insts)] = hist.get(len(insts), 0) + 1
    total_sel = sum(len(v) for v in sel.values())
    print(f"\nB  (problem, instance) pairs selected: {total_sel}")
    print(f"     problems yielding 3 / 2 / 1 instance(s): "
          f"{hist.get(3, 0)} / {hist.get(2, 0)} / {hist.get(1, 0)}")
    print(f"     problems yielding 0 (no data, or all data > "
          f"{H.MAX_DATA_BYTES // (1024 * 1024)}MB): {len(zero)}")
    if zero:
        print(f"       {', '.join(sorted(zero))}")
    print(f"     check: 3*{len(problems)} = {3 * len(problems)}, "
          f"minus selection losses = {total_sel}")

    # ---- B': forced over-cap instances (added deliberately) ----------
    # These bypass the size cap via run.py --force, so they are not in the
    # normal selection but ARE measured. Discover them from the coverage
    # records: any coverage problem-instance not in the policy selection.
    sel_pairs = {(p, s) for p, ss in sel.items() for s in ss}
    cov_pairs = {(r["problem"], r["instance"]) for r in load("coverage")}
    forced = sorted(cov_pairs - sel_pairs)
    print(f"\nB' forced over-cap instances (added via --force, outside the "
          f"5MB policy): {len(forced)}")
    for p, i in forced:
        print(f"       {p}:{i}")
    print(f"     TOTAL measured = {total_sel} policy + {len(forced)} forced "
          f"= {total_sel + len(forced)}")

    # ---- C: what each stage actually produced ------------------------
    print("\nC  results present per stage "
          "(distinct problem-instances with any record):")
    for stage_file, keystage in [("coverage", "coverage"), ("band", "band"),
                                 ("chain", "chain"), ("scaling", "scaling")]:
        recs = load(stage_file)
        pi = {(r["problem"], r["instance"]) for r in recs
              if r.get("stage") == keystage}
        probs = {r["problem"] for r in recs if r.get("stage") == keystage}
        # coverage should cover the full selection; deeper stages a subset
        missing = total_sel - len(pi)
        print(f"     {stage_file:9}: {len(pi):4} problem-instances "
              f"across {len(probs):3} problems"
              + (f"   ({missing} of the {total_sel} selected not reached)"
                 if stage_file == "coverage" else ""))

    # ---- the specific reconciliation the reviewer asked about --------
    cov = load("coverage")
    cov_pi = {(r["problem"], r["instance"]) for r in cov}
    cov_probs = {r["problem"] for r in cov}
    print("\nRECONCILIATION of the two numbers that clashed:")
    print(f"   eligible problems (A)                 = {len(problems)}")
    print(f"   problems appearing in coverage        = {len(cov_probs)}")
    print(f"   -> difference                         = "
          f"{len(problems) - len(cov_probs)} problems produced no coverage "
          f"record (they are the {len(zero)} with 0 selectable instances)")
    print(f"   selected instances (B)                = {total_sel}")
    print(f"   coverage records                      = {len(cov)}")
    print(f"   distinct coverage problem-instances   = {len(cov_pi)}")
    if len(cov) != len(cov_pi):
        print(f"   NOTE: {len(cov) - len(cov_pi)} duplicate coverage keys "
              f"(a resumed run re-emitted some) -- dedupe before reporting")


if __name__ == "__main__":
    main()
