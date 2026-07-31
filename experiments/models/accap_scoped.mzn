% ACCAP subset-scoped structural facet only (for the Fig 7 knee).
include "accap.mzn";
include "experimental/facet.mzn";
include "globals.mzn";

int: OBJ_BOUND;
constraint objective <= OBJ_BOUND;
int: SUBSET;
set of int: FS = 1..min(SUBSET, flights);
int: MID = sum(cNum) div 2;

var bool: subset_lower ::facet("subset_lower",
    "the subset of flights all fit within the lower half of the counters")
  = forall(f in FS)(yCoor[f] + cNum[f] - 1 <= MID);
