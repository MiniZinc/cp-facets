% Open-shop structural question-facets (definitions are global constraints or
% aggregates, not single-variable values). Explored inside a near-optimal
% makespan band. Identifiers are openshop.mzn's real ones: job_task_start
% [jobs, tasks] (task k of job j runs on machine k), job_task_duration, objective.
include "openshop.mzn";
include "experimental/facet.mzn";
include "globals.mzn";

int: OBJ_BOUND;
constraint objective <= OBJ_BOUND;

int: SUBSET;
int: n_diag = min(n_jobs, n_tasks_per_job);
set of int: S = 1..min(SUBSET, n_diag);       % diagonal tasks (job i, machine i)
int: H = OBJ_BOUND div 2;

% ---- P1 DISJUNCTIVE over a subset -------------------------------------
% The diagonal tasks sit on distinct jobs AND distinct machines, so the model
% never forces them apart. Can they nonetheless be run strictly one at a time?
var bool: diag_serial ::facet("diag_serial",
    "the diagonal tasks (job i on machine i) can run one at a time")
  = disjunctive([job_task_start[i, i] | i in S],
                [job_task_duration[i, i] | i in S]);

% ---- P2 subset packed into the first half of the makespan -------------
var bool: diag_first_half ::facet("diag_first_half",
    "the diagonal tasks all finish within the first half of the makespan")
  = forall(i in S)(job_task_start[i, i] + job_task_duration[i, i] <= H);

% ---- P3 COUNTING COMPARISON between two machines ----------------------
var bool: m1_leads ::facet("m1_leads",
    "machine 1 starts more jobs before the midpoint than machine 2")
  = sum(j in jobs)(bool2int(job_task_start[j, 1] <= H))
  > sum(j in jobs)(bool2int(job_task_start[j, 2] <= H));

% ---- P5 ORDERING CONJUNCTION -----------------------------------------
% Job 1 visits machines 1, 2, 3 in that order (non-overlapping, ascending).
var bool: job1_order ::facet("job1_order",
    "job 1 visits machines 1, 2 and 3 in that order")
  = job_task_start[1, 1] + job_task_duration[1, 1] <= job_task_start[1, 2]
 /\ job_task_start[1, 2] + job_task_duration[1, 2] <= job_task_start[1, 3];
