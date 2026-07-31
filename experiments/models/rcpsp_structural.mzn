% RCPSP question-facets whose *definitions* are global constraints.
%
% Each candidate reifies a structural property of the schedule, not a value of a
% single variable. Explored inside a near-optimal makespan band.

include "rcpsp.mzn";
include "experimental/facet.mzn";
include "globals.mzn";

int: OBJ_BOUND;
constraint objective <= OBJ_BOUND;

% A hand-picked subset of tasks to ask structural questions about.
set of int: S = 1..min(SUBSET, n_tasks);
int: SUBSET;
int: H = OBJ_BOUND div 2;

% ---- 1. DISJUNCTIVE over a subset -------------------------------------
% The model only requires these tasks to respect a *cumulative* resource cap.
% Can they nevertheless be run one-at-a-time, never overlapping?
var bool: serialisable ::facet("serialisable",
    "tasks 1..8 can be run strictly one at a time, never overlapping")
  = disjunctive([s[i] | i in S], [d[i] | i in S]);

% ---- 2. CUMULATIVE at a tighter capacity ------------------------------
% Can the subset be scheduled using at most half of resource 1's capacity?
var bool: half_resource ::facet("half_resource",
    "tasks 1..8 fit within half of resource 1's capacity")
  = cumulative([s[i] | i in S], [d[i] | i in S],
               [rr[1, i] | i in S], max(1, rc[1] div 2));

% ---- 3. COUNTING COMPARISON across two groups -------------------------
% Is the first half of the horizon busier than the second, by task count?
var bool: front_heavy ::facet("front_heavy",
    "more tasks start in the first half of the horizon than in the second")
  = sum(i in Tasks) (bool2int(s[i] <= H))
  > sum(i in Tasks) (bool2int(s[i] > H));

% ---- 4. COUNTING COMPARISON between two resources ---------------------
% Does resource 1 carry more of the early work than resource 2?
var bool: r1_leads ::facet("r1_leads",
    "resource 1 carries more early load than resource 2")
  = sum(i in Tasks) (rr[1, i] * bool2int(s[i] <= H))
  > sum(i in Tasks) (rr[2, i] * bool2int(s[i] <= H));

% ---- 5. ORDERING CONJUNCTION ------------------------------------------
% Splits the space by the relative order of three tasks: this specific
% permutation versus every other.
var bool: order_1_2_3 ::facet("order_1_2_3",
    "tasks 1, 2 and 3 run in that order")
  = s[1] + d[1] <= s[2] /\ s[2] + d[2] <= s[3];

% ---- 6. GLOBAL CARDINALITY over start buckets -------------------------
% Bucket each task's start into quarters of the horizon; is the work spread
% so that no quarter takes more than half the tasks?
var bool: spread_evenly ::facet("spread_evenly",
    "no quarter of the horizon holds more than half the task starts")
  = let {
      array[Tasks] of var 0..3: bucket
        = [min(3, s[i] * 4 div max(1, OBJ_BOUND)) | i in Tasks];
    } in global_cardinality_low_up(bucket, [0, 1, 2, 3],
           [0, 0, 0, 0], [n_tasks div 2 | _ in 0..3]);
