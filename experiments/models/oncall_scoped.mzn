% On-call rostering subset-scoped structural facet only (for the Fig 7 knee):
% all_different over a growing subset of days.
include "oc-roster.mzn";
include "experimental/facet.mzn";
include "globals.mzn";

int: OBJ_BOUND;
constraint objective <= OBJ_BOUND;
int: SUBSET;
set of int: DS = 1..min(SUBSET, num_days);

var bool: days_distinct ::facet("days_distinct",
    "the subset of days are each covered by a different staff member")
  = all_different([roster[d] | d in DS]);
