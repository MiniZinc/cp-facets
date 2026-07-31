#!/usr/bin/env python3
"""Rewrite the benchmark machine's absolute paths out of the measurements.

The harness records a subprocess's full command line when it fails, and
MiniZinc quotes absolute filenames in its error messages.  Five records out of
the ~12,000 shipped therefore carry the paths of the machine the sweep ran on.
Nothing else in the data does — the analysis keys on `problem` and `instance`,
never on a path.

This script rewrites those prefixes to the harness's own variable names
(`$BENCHMARKS_DIR`, `$HUUB_BIN`, `$FZN_CACHE`, ...), so the records stay
readable and the substitution is obvious to anyone reading them.  It lives in
the archive so the transformation is DISCLOSED rather than silently baked in.

It is idempotent, and it only ever touches these prefixes: no field is dropped,
no record is removed, and the counts every analysis script prints are unchanged
(verified by regenerating all published tables and diffing them).

    python3 scrub_paths.py --check     # report what would change; exit 1 if any
    python3 scrub_paths.py             # rewrite in place
    python3 scrub_paths.py --check     # confirm nothing identifying is left

`RESULTS_DIR` selects the directory to work on (default: the shipped one).
"""

import argparse
import re
import sys

import config

# Ordered longest-prefix-first: the huub binary sits under the cp-facets tree,
# so it has to be replaced before the tree itself.
PREFIXES = [
    ("/home/guido/Projects/cp-facets/huub/target/release/huub", "$HUUB_BIN"),
    ("/home/guido/Projects/cp-facets/huub/share/minizinc/huub", "$HUUB_MZN_LIB"),
    ("/home/guido/Projects/Thornbill/minizinc-benchmarks/problems", "$BENCHMARKS_DIR"),
    ("/home/guido/Projects/cp-facets/fzn", "$FZN_CACHE"),
    ("/home/guido/Projects/cp-facets/results", "$RESULTS_DIR"),
    ("/home/guido/Projects/cp-facets/huub", "$HUUB_SRC"),
    ("/home/guido/Projects/cp-facets", "$ROOT"),
]

# Anything still looking like a personal path after the rewrite is a leak the
# table above does not cover, and must be looked at by hand rather than guessed
# at. `--check` fails on these.
RESIDUE = re.compile(r"/(home|Users)/[A-Za-z0-9_.-]+")

# Files worth scrubbing: the measurements, plus the harness's own logs.
PATTERNS = ("*.jsonl", "*.log", "*.txt")


def scrub(text):
    """Apply the prefix map. Returns (new_text, {prefix: count})."""
    hits = {}
    for old, new in PREFIXES:
        n = text.count(old)
        if n:
            hits[old] = n
            text = text.replace(old, new)
    return text, hits


def main():
    ap = argparse.ArgumentParser(description=__doc__.split("\n")[0])
    ap.add_argument("--check", action="store_true",
                    help="report only; exit 1 if anything would change or any "
                         "unmapped personal path remains")
    a = ap.parse_args()

    root = config.RESULTS_DIR
    if not root.exists():
        raise SystemExit(f"no such results directory: {root}")
    files = sorted({p for pat in PATTERNS for p in root.glob(pat)})
    if not files:
        raise SystemExit(f"no data files in {root}")

    print(f"{'checking' if a.check else 'scrubbing'} {len(files)} files in {root}\n")
    changed = residue = 0
    for p in files:
        text = p.read_text(errors="surrogateescape")
        new, hits = scrub(text)
        left = sorted({m.group(0) for m in RESIDUE.finditer(new)})
        status = []
        if hits:
            changed += 1
            status += [f"{n}x {old}" for old, n in hits.items()]
        if left:
            residue += 1
            status.append(f"UNMAPPED: {', '.join(left)}")
        if status:
            print(f"  {p.name}")
            for s in status:
                print(f"      {s}")
        if hits and not a.check:
            p.write_text(new, errors="surrogateescape")

    print()
    if a.check:
        print(f"{changed} file(s) would change, {residue} carry unmapped "
              f"personal paths")
        if changed or residue:
            print("run `python3 scrub_paths.py` (and add any UNMAPPED prefix "
                  "to PREFIXES first)")
        else:
            print("clean: no machine-identifying path in the measurements")
        return 1 if (changed or residue) else 0

    print(f"rewrote {changed} file(s)")
    if residue:
        print(f"WARNING: {residue} file(s) still carry an unmapped personal "
              f"path — add it to PREFIXES and re-run")
        return 1
    print("re-run the analysis and diff out/ to confirm nothing moved")
    return 0


if __name__ == "__main__":
    sys.exit(main())
