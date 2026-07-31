% On-call rostering structural question-facets. Identifiers are oc-roster.mzn's
% real ones: roster[1..num_days] (staff on-call each day), weekend_days_oc[staff]
% (weekends each staff covers), staff, num_days, objective. The model already
% forbids three-in-a-row and consecutive weekends, so those are NOT asked.
include "oc-roster.mzn";
include "experimental/facet.mzn";
include "globals.mzn";

int: OBJ_BOUND;
constraint objective <= OBJ_BOUND;

int: SUBSET;
set of int: DS = 1..min(SUBSET, num_days);     % a subset of the days

% ---- P6 SUBSET ALL-DIFFERENT -----------------------------------------
% Are the first SUBSET days each covered by a different staff member, or must
% some staff repeat within that window?
var bool: days_distinct ::facet("days_distinct",
    "the subset of days are each covered by a different staff member")
  = all_different([roster[d] | d in DS]);

% ---- P3 COUNTING COMPARISON between two staff -------------------------
var bool: s1_more_weekends ::facet("s1_more_weekends",
    "staff 1 covers more weekends than staff 2")
  = weekend_days_oc[1] > weekend_days_oc[2];

% ---- P4 GLOBAL CARDINALITY band --------------------------------------
% Is the whole roster balanced: every staff member on-call within [LO, HI] days?
int: LO = num_days div (2 * num_staff);
int: HI = (2 * num_days) div num_staff;
var bool: balanced ::facet("balanced",
    "every staff member is rostered between LO and HI days in total")
  = global_cardinality_low_up(roster, [s | s in staff],
        [LO | s in staff], [HI | s in staff]);
