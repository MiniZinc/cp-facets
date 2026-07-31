% RCPSP subset-scoped structural facets only (globals over a growing subset S),
% for the Fig 7 subset-size knee. The all-variable facets live in the full
% wrapper (rcpsp_structural.mzn) and are the expensive baseline this contrasts.
include "rcpsp.mzn";
include "experimental/facet.mzn";
include "globals.mzn";

int: OBJ_BOUND;
constraint objective <= OBJ_BOUND;
int: SUBSET;
set of int: S = 1..min(SUBSET, n_tasks);

var bool: serialisable ::facet("serialisable",
    "tasks in S can be run strictly one at a time")
  = disjunctive([s[i] | i in S], [d[i] | i in S]);

var bool: half_resource ::facet("half_resource",
    "tasks in S fit within half of resource 1's capacity")
  = cumulative([s[i] | i in S], [d[i] | i in S],
               [rr[1, i] | i in S], max(1, rc[1] div 2));
