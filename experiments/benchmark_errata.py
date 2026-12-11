"""Known errors in the benchmark suite's metadata.json, and their corrections.

The harness reads each problem's optimisation direction (`kind`: min / max /
sat) from the suite's metadata.json. For three problems that field disagrees
with the model's own `solve` item:

  problem          metadata.json   model's solve item
  roster-sickness  min             maximize objective
  cyclic-rcpsp     sat             minimize ...
  sugiyama         sat             minimize ...

roster-sickness is in the measured data, and the wrong direction matters in
two places:

  * the interval-facet oracle compares a chain's *lower* end against the
    branch-and-bound optimum for minimisation and its *upper* end for
    maximisation. With "min", roster-sickness/large-2-2 compared its lower end
    (188,347) against the optimum (191,062) and was counted as the single
    miss. Its upper end is 191,062: the chain derived the optimum exactly.
  * the near-optimal band stage (E7) widens the band away from the optimum. It
    took the bound's direction from the metadata (optimum x (1 + tol)) but the
    constraint's sense from the flattened model (`>=`), so every roster-sickness
    band with tol > 0 asked for "objective >= more than the optimum" and came
    back infeasible. Those records are artefacts; the tol = 0 band (bound =
    optimum) is unaffected.

Branch-and-bound itself, and the chains, take the direction from the flattened
model, so their measurements are correct; only the harness's interpretation
was wrong. The corrections below are applied when results are loaded, so the
shipped raw measurements stay exactly as recorded.

cyclic-rcpsp and sugiyama are NOT corrected: "sat" excluded them from the
optimisation experiments (intervals, bands) altogether, so they are not in the
measured data, and correcting them would change the population a re-run
measures. They are listed for completeness.
"""

KIND = {"roster-sickness": "max"}

# Labelled "sat" but optimising; documented, deliberately not corrected.
UNCORRECTED = {"cyclic-rcpsp": "min", "sugiyama": "min"}


def kind(problem, recorded):
    """The correct optimisation direction for `problem`."""
    return KIND.get(problem, recorded)


def correct(r):
    """Correct one result record in place; return it.

    `kind` is replaced by the correct direction (the recorded value is kept in
    `kind_recorded`). Band-stage records with tol > 0 whose direction was wrong
    were measured against a bound on the wrong side of the optimum; their
    `status` becomes "wrong-direction" (the recorded one is kept in
    `status_recorded`), so every `status == "ok"` filter drops them and every
    status tally shows them.
    """
    p = r.get("problem")
    if p not in KIND or r.get("kind") == KIND[p] or "kind" not in r:
        return r
    r["kind_recorded"] = r["kind"]
    r["kind"] = KIND[p]
    if r.get("stage") == "band" and r.get("tolerance"):
        r["status_recorded"] = r.get("status")
        r["status"] = "wrong-direction"
    return r
