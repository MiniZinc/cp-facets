# The running example

This directory contains the running example of the paper: six customers, three
vans, and a solution set small enough to list in full. Every number the paper
quotes about it can be checked twice:

- by brute force, independently of any solver (`enumerate.py`, output in
  `enumerate_output.txt`);
- with the Huub facet engine itself (`huub_session.txt` and `huub_structural.txt`
  are transcripts of `huub facet` sessions).

## The instance

Six customers A–F along a single road are assigned to three vans. Customers B
and E are the two ends of a parcel, so they must share a van. Capacities must be
respected, and each van that is used drives out to its farthest customer and
back. The cost is the total distance driven.

| customer | A | B | C | D | E | F |
|---|---|---|---|---|---|---|
| demand   | 2 | 1 | 1 | 3 | 1 | 6 |
| distance | 3 | 6 | 1 | 2 | 2 | 7 |

| van      | v1 | v2 | v3 |
|---|---|---|---|
| capacity | 8 | 6 | 2 |

The instance has 14 solutions (of 3⁶ = 729 assignments). Their costs range from
20 to 32.

## Properties

The model (`fleet.mzn`) declares the properties the paper explores. The labels
in the model and the transcripts correspond to the paper's notation as follows:

| model | paper | meaning | on the full instance |
|---|---|---|---|
| `use_v3`  | use(v3) | the small van v3 is used | facet |
| `same_AD` | A∼D | A and D share a van | facet |
| `same_CF` | C∼F | C and F share a van | facet |
| `same_AF` | A∼F | A and F share a van | facet |
| `F_on_v1` | F→v1 | F rides on van v1 | facet |
| `use_v2`  | use(v2) | van v2 is used | forced true |
| `same_DF` | D∼F | D and F share a van | forced false |
| `same_BE` | B∼E | B and E share a van | forced true (a hard constraint) |
| `cost`    | *cost* | total distance driven, 20..32 | interval facets `cost <= k`, k = 20..31 |
| `spread`  | *spread* | 3 − nvalue of the vans of A, C, D, 0..2 | interval facets `spread <= k`, k = 0..1 |

`fleet_structural.mzn` adds one more Boolean property, `alldiff_ACD` (A, C and
D are on three different vans), defined by a global constraint. It does not
change the solutions, but it changes the weights, because they count facets.

Every property is a function of the van assignment, so adding or removing a
property never changes the solution set.

## Files

| file | contents |
|---|---|
| `fleet.mzn` | the model, with all properties above |
| `fleet_structural.mzn` | the model plus `alldiff_ACD` |
| `enumerate.py` | brute-force enumeration of every number about the example |
| `enumerate_output.txt` | its output: solution table, classification, navigation steps, weights, redirections, interval facets, near-optimal bands, and traces of the classification and interval algorithms |
| `solution_table.tex` | the solution table as printed in the paper (generated) |
| `session.txt`, `session_structural.txt` | the commands for the two `huub facet` sessions |
| `run_session.py` | runs `huub facet` on a session file and echoes each command into the transcript |
| `huub_session.txt`, `huub_structural.txt` | the resulting transcripts |
| `regenerate.sh` | rebuilds all generated files |

The session follows the paper's examples: classification and weights on the
full instance, a track that leaves the small van at home, the redirection
needed to put C and F together, interval facets on `cost`, the cost of a
property, the soft constraint `spread`, and the structural property. In the
REPL, `assert` activates a facet (`assert 0 false` activates the negative
literal of facet 0), `withdraw` drops the most recent step, and `reset` drops
all of them.

## Reproducing

`enumerate.py` needs only Python 3:

```sh
python3 running-example/enumerate.py                    # everything
python3 running-example/enumerate.py --latex --forced   # the paper's table
```

To regenerate the transcripts as well, build the solver in the `huub/`
submodule (`cargo build --release` in `huub/`) and run

```sh
MINIZINC=/path/to/minizinc running-example/regenerate.sh
```

`regenerate.sh` uses the `huub/` submodule unless `HUUB_DIR` points to another
Huub build with the facets engine, and it needs MiniZinc 2.9.7 or later. It
rewrites all generated files in this directory, so `git diff` shows whether
anything changed.
