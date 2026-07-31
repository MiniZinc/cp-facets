#!/usr/bin/env python3
"""Mechanically inject facet candidates into a Huub JSON FlatZinc file.

Everything here is a pure JSON rewrite of an already-flattened model, so one
flatten per instance feeds every configuration. Model-level names survive in the
`output` section, so injected facets carry readable labels.
"""
import json
import random
import re


# ---------------------------------------------------------------- utilities

def fresh(d, stem):
    i = 0
    while f"{stem}_{i}_" in d["variables"] or f"{stem}_{i}_" in d.get("arrays", {}):
        i += 1
    return f"{stem}_{i}_"


def domain_values(var, cap=512):
    dom = var.get("domain")
    if not dom:
        return None
    vals = []
    for rng in dom:
        lo, hi = (rng if isinstance(rng, list) else (rng, rng))
        if hi - lo > cap:
            return None
        vals.extend(range(lo, hi + 1))
        if len(vals) > cap:
            return None
    return vals


def domain_bounds(var):
    dom = var.get("domain")
    if not dom:
        return None
    lo = min(r[0] if isinstance(r, list) else r for r in dom)
    hi = max(r[1] if isinstance(r, list) else r for r in dom)
    return lo, hi


def output_entries(d):
    """[(label, varname, type)] for model-level output variables."""
    out = []
    for name in d.get("output", []):
        if name in d.get("arrays", {}):
            arr = d["arrays"][name]
            els = arr["a"] if isinstance(arr, dict) else arr
            for i, e in enumerate(els):
                if isinstance(e, str) and e in d["variables"]:
                    out.append((f"{name}[{i + 1}]", e, d["variables"][e]["type"]))
        elif name in d["variables"]:
            out.append((name, name, d["variables"][name]["type"]))
    return out


def parse_solution(text):
    """Parse a Huub FlatZinc solution block into {label: value}.

    Handles `x = 3;` and `xs = [1,2,3];`, mapping the latter to `xs[i]` labels
    so the keys line up with `output_entries`.
    """
    vals = {}
    for m in re.finditer(r"^(\w+)\s*=\s*(.+?);\s*$", text, re.M):
        name, raw = m.group(1), m.group(2).strip()
        if raw.startswith("["):
            try:
                items = [x.strip() for x in raw[1:-1].split(",") if x.strip()]
                for i, it in enumerate(items):
                    vals[f"{name}[{i + 1}]"] = it
            except Exception:
                continue
        else:
            vals[name] = raw
    return vals


def _as_int(s):
    try:
        return int(s)
    except (TypeError, ValueError):
        return None


# ---------------------------------------------------------------- injection

def inject_bool_facets(d, k, seed=0, solution=None, strategy="solution"):
    """Inject up to k Boolean facet candidates over output decision variables.

    `strategy` picks the value each `x = v` candidate tests:
      solution - the value x took in `solution` (guarantees brave-true, so the
                 candidate is a facet unless genuinely forced)
      midpoint - the middle of x's domain
      random   - a uniformly chosen domain value
    Returns (n_injected, n_bool, n_int).
    """
    rng = random.Random(seed)
    cands = output_entries(d)
    rng.shuffle(cands)
    lits, labels, n_bool, n_int = [], [], 0, 0
    for label, var, ty in cands:
        if len(lits) >= k:
            break
        if ty == "bool":
            lits.append(var)
            labels.append(label)
            n_bool += 1
            continue
        if ty != "int":
            continue
        vals = domain_values(d["variables"][var])
        if vals is None:
            # Domain too wide to enumerate (common for scheduling start times).
            # Fall back to a threshold candidate `x <= v`, which needs only the
            # bounds. Without this, every wide-domain model reports no
            # candidates at all.
            bounds = domain_bounds(d["variables"][var])
            if not bounds or bounds[0] >= bounds[1]:
                continue
            lo, hi = bounds
            v = None
            if strategy == "solution" and solution:
                v = _as_int(solution.get(label))
            if v is None or not (lo <= v < hi):
                v = lo + (hi - lo) // 2 if strategy != "random" else rng.randint(lo, hi - 1)
            v = max(lo, min(v, hi - 1))    # keep both polarities reachable
            b = fresh(d, "FACET_B")
            d["variables"][b] = {"type": "bool"}
            d["constraints"].append({"id": "int_le_reif", "args": [var, v, b]})
            lits.append(b)
            labels.append(f"{label}<={v}")
            n_int += 1
            continue
        if len(vals) < 2:
            continue
        v = None
        if strategy == "solution" and solution:
            v = _as_int(solution.get(label))
            if v is not None and v not in vals:
                v = None
        if v is None:
            v = vals[len(vals) // 2] if strategy != "random" else rng.choice(vals)
        b = fresh(d, "FACET_B")
        d["variables"][b] = {"type": "bool"}
        d["constraints"].append({"id": "int_eq_reif", "args": [var, v, b]})
        lits.append(b)
        labels.append(f"{label}={v}")
        n_int += 1
    if not lits:
        return 0, 0, 0
    d["constraints"].append({
        "id": "huub_facet",
        "args": [lits,
                 [{"string": l} for l in labels],
                 [{"string": ""} for _ in labels]],
    })
    return len(lits), n_bool, n_int


def inject_objective_chain(d):
    """Turn the objective into a native (on-demand) integer facet chain.

    The chain carries only the objective variable and its declared bounds
    `[lo, hi]`; Huub mints the order-encoding literal for each probed threshold
    `obj <= t` on demand, so nothing is materialised and there is no rung cap —
    a wide-domain objective is as cheap as a narrow one. `rungs`/`capped` are
    kept in the record (domain size, always uncapped) so the native run lines up
    with the old rung-based `chain.jsonl` for comparison.
    """
    obj = d.get("solve", {}).get("objective")
    if not obj or obj not in d["variables"]:
        return None
    b = domain_bounds(d["variables"][obj])
    if not b:
        return None
    lo, hi = b
    d["constraints"].append({
        "id": "huub_facet_chain",
        "args": [obj, lo, hi, {"string": "objective"}, {"string": ""}],
    })
    return {"lo": lo, "hi": hi, "rungs": hi - lo + 1, "capped": False}


def inject_objective_band(d, bound):
    """Constrain the objective to a near-optimal band (E7).

    Direction follows the model's own solve method, so `maximize` bands from
    below. Returns the sense actually applied, or None if there is no objective.
    """
    solve = d.get("solve", {})
    obj = solve.get("objective")
    if not obj or obj not in d["variables"]:
        return None
    method = solve.get("method", "satisfy")
    if method == "minimize":
        d["constraints"].append({"id": "int_lin_le", "args": [[1], [obj], bound]})
        sense = "<="
    elif method == "maximize":
        d["constraints"].append({"id": "int_lin_le", "args": [[-1], [obj], -bound]})
        sense = ">="
    else:
        return None
    return {"sense": sense, "bound": bound}


def expose_objective(d):
    """Ensure the objective variable is printed in the solution output.

    The incumbent is read back by name from huub's output, but only 63% of the
    suite's optimisation models happen to list the objective in their output
    section (atsp's is a bare `X_INTRODUCED_47_`). Without this the incumbent
    silently reads as absent and the whole band stage is skipped for that
    instance. Returns the objective variable's name, or None.
    """
    obj = d.get("solve", {}).get("objective")
    if not obj or obj not in d.get("variables", {}):
        return None
    out = d.setdefault("output", [])
    if obj not in out:
        out.append(obj)
    return obj


def to_satisfy(d):
    """Drop the optimisation direction: facets explore a feasible region."""
    d["solve"] = {"method": "satisfy"}


def strip(d, kind):
    """Remove injected facet constraints of one kind (to time the parts apart)."""
    d["constraints"] = [c for c in d["constraints"] if c["id"] != kind]


def load(path):
    with open(path) as f:
        return json.load(f)


def save(d, path):
    with open(path, "w") as f:
        json.dump(d, f)
