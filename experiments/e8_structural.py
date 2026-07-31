#!/usr/bin/env python3
"""E8 — structural facets (RQ8). Standalone driver: the candidates are defined by
global constraints in hand-authored wrapper models, so this needs a different
flatten path than run.py (it flattens a wrapper with -I <benchdir> and -D
OBJ_BOUND/SUBSET, in a +5% near-optimal band).

Emits results/structural.jsonl with three sub-stages:
  e8scaling : Fig 7 — classification time vs SUBSET, scoped-only wrappers.
  e8full    : Table 7 — per-facet open/forced/folded + joint time, full wrappers.
  e8sound   : both-polarity assert check on one instance (two-sidedness).

Paths auto-detect laptop vs monster. Run:
  <python> e8_structural.py            (all models)
  <python> e8_structural.py rcpsp      (one model)
"""
import json
import math
import os
import re
import subprocess
import sys
import time
from pathlib import Path

HOME = Path.home()
HERE = Path(__file__).resolve().parent
MODELS = HERE / "models"


def _first(cands, marker=None):
    """First candidate that exists (or, if marker given, whose marker exists)."""
    for p in cands:
        if (p / marker).exists() if marker else p.exists():
            return p
    return cands[-1]


MZN = _first([Path("/Applications/MiniZincIDE.app/Contents/Resources/minizinc"),
              HOME / "Projects/Thornbill/MiniZincIDE-2.9.7-bundle-linux-x86_64/bin/minizinc"])
# REPO must be the huub tree itself (marker: the huub minizinc library). On the
# laptop that is the repo root; on monster it is ~/Projects/cp-facets/huub, NOT
# HERE.parents[1] (= ~/Projects, which merely exists).
REPO = _first([HERE.parents[1], HOME / "Projects/cp-facets/huub"],
              marker="share/minizinc/huub")
GLIB = REPO / "share/minizinc/huub"
HUUB = REPO / "target/release/huub"
BENCH = _first([HOME / "Programming/MiniZinc/minizinc-benchmarks/problems",
                HOME / "Projects/Thornbill/minizinc-benchmarks/problems"])
OUT = _first([HERE / "results", HOME / "Projects/cp-facets/results"])
SCRATCH = Path(os.environ.get("TMPDIR", "/tmp")) / "e8work"
SCRATCH.mkdir(parents=True, exist_ok=True)

SUBSETS = [2, 4, 8, 16, 9999]     # 9999 == "all" (clamped by min() in the model)
BAND_TOL = 0.05

CONFIG = [
    {"name": "rcpsp", "benchdir": "rcpsp", "orig": "rcpsp.mzn",
     "full": "rcpsp_structural.mzn", "scoped": "rcpsp_scoped.mzn",
     "facets": ["serialisable", "half_resource", "front_heavy", "r1_leads",
                "order_1_2_3", "spread_evenly"],
     "instances": ["13", "06", "09"]},
    {"name": "openshop", "benchdir": "openshop", "orig": "openshop.mzn",
     "full": "openshop_structural.mzn", "scoped": "openshop_scoped.mzn",
     "facets": ["diag_serial", "diag_first_half", "m1_leads", "job1_order"],
     "instances": ["j7per10-1", "gp10-4"]},
    {"name": "accap", "benchdir": "accap", "orig": "accap.mzn",
     "full": "accap_structural.mzn", "scoped": "accap_scoped.mzn",
     "facets": ["subset_lower", "a1_low", "stack_order"],
     "instances": ["accap_a3_f20_t10", "accap_a4_f30_t15"]},
    {"name": "oncall", "benchdir": "on-call-rostering", "orig": "oc-roster.mzn",
     "full": "oncall_structural.mzn", "scoped": "oncall_scoped.mzn",
     "facets": ["days_distinct", "s1_more_weekends", "balanced"],
     "instances": ["4s-10d", "4s-23d", "10s-100d-C"]},
]


def run(cmd, timeout):
    t0 = time.time()
    try:
        p = subprocess.run(cmd, capture_output=True, text=True, timeout=timeout)
        return p.returncode, p.stdout + p.stderr, time.time() - t0, False
    except subprocess.TimeoutExpired:
        return -9, "", time.time() - t0, True


def stat_block(text, block):
    m = re.search(r'blockType="' + re.escape(block) + r'"(.*?)%%%mzn-stat-end',
                  text, re.S)
    d = {}
    if m:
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


def flatten_wrapper(model, benchdir, data, obj_bound, subset, tag):
    out = SCRATCH / f"{tag}.fzn.json"
    cmd = [str(MZN), "-c", "--solver", "org.minizinc.mzn-fzn", "-G", str(GLIB),
           "-I", str(BENCH / benchdir), "--fzn-format", "json",
           "--output-fzn-to-file", str(out), str(MODELS / model),
           "-d", str(BENCH / benchdir / "data" / f"{data}.json"),
           "-D", f"OBJ_BOUND={obj_bound}; SUBSET={subset};"]
    rc, txt, el, to = run(cmd, 300)
    if to or rc != 0 or not out.exists():
        return None, txt[-300:]
    return out, None


def incumbent(benchdir, orig, data):
    out = SCRATCH / f"orig_{benchdir}_{data}.fzn.json"
    if not out.exists():
        cmd = [str(MZN), "-c", "--solver", "org.minizinc.mzn-fzn", "-G", str(GLIB),
               "-I", str(BENCH / benchdir), "--fzn-format", "json",
               "--output-fzn-to-file", str(out), str(BENCH / benchdir / orig),
               "-d", str(BENCH / benchdir / "data" / f"{data}.json")]
        rc, txt, el, to = run(cmd, 300)
        if not out.exists():
            return None
    rc, txt, el, to = run([str(HUUB), str(out), "-f", "--time-limit", "60s"], 90)
    m = re.findall(r"objective = (-?\d+)", txt)
    return int(m[-1]) if m else None


def classify(fzn, budget=120):
    rc, txt, el, to = run([str(HUUB), "facet", str(fzn), "--list", "--statistics",
                           "-f", "-t", f"{budget}s"], budget + 30)
    init = stat_block(txt, "facetInit")
    return {"facetTime": init.get("facetTime"), "facetProbes": init.get("facetProbes"),
            "open": facets_from(txt), "wall_s": el, "timeout": to}


def candidates_in_fzn(fzn, facets):
    """Which declared facet names survived flattening (were not constant-folded)."""
    txt = fzn.read_text()
    return [f for f in facets if f'"{f}"' in txt]


def soundness(fzn, open_facets):
    """Assert each open facet both polarities; both must recompute without the
    model going infeasible (a facet is two-sided by construction, so this catches
    gross reification wiring errors)."""
    results = {}
    for i, name in enumerate(open_facets):
        ok_both = True
        # scripted REPL: assert each polarity; a facet is two-sided by
        # construction, so neither assert may make the model infeasible. This
        # exercises the reification in the solver (catches gross wiring errors)
        # without depending on the `solution` command's availability.
        for pol in ("true", "false"):
            script = f"assert {i} {pol}\nquit\n"
            try:
                p = subprocess.run([str(HUUB), "facet", str(fzn), "-f", "-t", "60s"],
                                   input=script, capture_output=True, text=True,
                                   timeout=90)
                out = (p.stdout + p.stderr).lower()
                sat = "infeasible" not in out and "error" not in out
            except Exception:
                sat = False
            ok_both = ok_both and sat
        results[name] = ok_both
    return results


def main():
    only = sys.argv[1] if len(sys.argv) > 1 else None
    sink = open(OUT / "structural.jsonl", "a")

    def put(rec):
        rec["t"] = time.time()
        sink.write(json.dumps(rec) + "\n")
        sink.flush()

    for cfg in CONFIG:
        if only and cfg["name"] != only:
            continue
        for idx, inst in enumerate(cfg["instances"]):
            data_path = BENCH / cfg["benchdir"] / "data" / f"{inst}.json"
            if not data_path.exists():
                put({"stage": "e8skip", "model": cfg["name"], "instance": inst,
                     "status": "no-data"})
                print(f"  {cfg['name']}/{inst}: no data file, skip")
                continue
            inc = incumbent(cfg["benchdir"], cfg["orig"], inst)
            if inc is None:
                put({"stage": "e8skip", "model": cfg["name"], "instance": inst,
                     "status": "no-incumbent"})
                print(f"  {cfg['name']}/{inst}: no incumbent, skip")
                continue
            ob = max(inc, math.ceil(inc * (1 + BAND_TOL)))
            print(f"== {cfg['name']}/{inst}  incumbent={inc}  OBJ_BOUND={ob}")

            # --- Fig 7: scoped-only SUBSET sweep ---
            for sub in SUBSETS:
                fzn, err = flatten_wrapper(cfg["scoped"], cfg["benchdir"], inst,
                                           ob, sub, f"{cfg['name']}_{inst}_sc{sub}")
                rec = {"stage": "e8scaling", "model": cfg["name"], "instance": inst,
                       "subset": sub, "incumbent": inc, "obj_bound": ob}
                if not fzn:
                    rec["status"] = "flatten-failed"
                    rec["detail"] = err
                else:
                    c = classify(fzn)
                    rec.update({"status": "timeout" if c["timeout"] else "ok",
                                "facetTime": c["facetTime"], "facetProbes": c["facetProbes"],
                                "n_open": len(c["open"]) if c["open"] is not None else None})
                put(rec)
                print(f"   scoped SUBSET={sub}: {rec.get('facetTime')}s "
                      f"open={rec.get('n_open')} {rec['status']}")

            # --- Table 7: full wrapper, per-facet open/forced/folded ---
            fzn, err = flatten_wrapper(cfg["full"], cfg["benchdir"], inst, ob, 8,
                                       f"{cfg['name']}_{inst}_full")
            rec = {"stage": "e8full", "model": cfg["name"], "instance": inst,
                   "subset": 8, "incumbent": inc, "obj_bound": ob,
                   "facets": cfg["facets"]}
            if not fzn:
                rec["status"] = "flatten-failed"
                rec["detail"] = err
                put(rec)
                continue
            cand = candidates_in_fzn(fzn, cfg["facets"])
            c = classify(fzn)
            openf = c["open"] or []
            rec.update({"status": "timeout" if c["timeout"] else "ok",
                        "facetTime": c["facetTime"], "facetProbes": c["facetProbes"],
                        "open": openf,
                        "folded": [f for f in cfg["facets"] if f not in cand],
                        "forced": [f for f in cand if f not in openf]})
            put(rec)
            print(f"   FULL: open={openf} folded={rec['folded']} "
                  f"forced={rec['forced']} time={rec['facetTime']}s")

            # --- soundness on the first instance only ---
            if idx == 0 and openf:
                snd = soundness(fzn, openf)
                put({"stage": "e8sound", "model": cfg["name"], "instance": inst,
                     "subset": 8, "soundness": snd})
                print(f"   SOUND: {snd}")
    sink.close()
    print("e8 done ->", OUT / "structural.jsonl")


if __name__ == "__main__":
    main()
