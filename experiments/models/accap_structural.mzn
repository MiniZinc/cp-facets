% ACCAP structural question-facets. Identifiers are accap.mzn's real ones:
% yCoor[FLIGHT] (lowest counter ID a flight occupies), cNum[f] (counters it
% needs), FA[AIRLINE] (an airline's flights), objective. Placement is a 2D
% packing (diffn), so these ask about the counter geometry.
include "accap.mzn";
include "experimental/facet.mzn";
include "globals.mzn";

int: OBJ_BOUND;
constraint objective <= OBJ_BOUND;

int: SUBSET;
set of int: FS = 1..min(SUBSET, flights);     % 'S' is taken by accap.mzn
int: MID = sum(cNum) div 2;

% ---- P6/packing: a subset of flights confined to the lower counters ----
var bool: subset_lower ::facet("subset_lower",
    "the subset of flights all fit within the lower half of the counters")
  = forall(f in FS)(yCoor[f] + cNum[f] - 1 <= MID);

% ---- P3 COUNTING COMPARISON between two airlines ----------------------
var bool: a1_low ::facet("a1_low",
    "airline 1 places more of its flights in the lower half than airline 2")
  = sum(f in FA[1])(bool2int(yCoor[f] <= MID))
  > sum(f in FA[2])(bool2int(yCoor[f] <= MID));

% ---- P5 ORDERING CONJUNCTION -----------------------------------------
% Flights 1, 2, 3 occupy ascending, non-overlapping counter blocks.
var bool: stack_order ::facet("stack_order",
    "flights 1, 2 and 3 occupy ascending, non-overlapping counter blocks")
  = yCoor[1] + cNum[1] - 1 < yCoor[2]
 /\ yCoor[2] + cNum[2] - 1 < yCoor[3];
