% Open-shop subset-scoped structural facets only (for the Fig 7 knee).
include "openshop.mzn";
include "experimental/facet.mzn";
include "globals.mzn";

int: OBJ_BOUND;
constraint objective <= OBJ_BOUND;
int: SUBSET;
int: n_diag = min(n_jobs, n_tasks_per_job);
set of int: S = 1..min(SUBSET, n_diag);
int: H = OBJ_BOUND div 2;

var bool: diag_serial ::facet("diag_serial",
    "the diagonal tasks can run one at a time")
  = disjunctive([job_task_start[i, i] | i in S],
                [job_task_duration[i, i] | i in S]);

var bool: diag_first_half ::facet("diag_first_half",
    "the diagonal tasks all finish within the first half of the makespan")
  = forall(i in S)(job_task_start[i, i] + job_task_duration[i, i] <= H);
