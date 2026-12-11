#!/bin/sh
# Regenerate every derived file in this directory from fleet*.mzn.
#
#   HUUB_DIR  a Huub tree with the facets engine, built with
#             `cargo build --release` (default: the huub/ submodule)
#   MINIZINC  the MiniZinc compiler, version 2.9.7 or later
#             (default: minizinc on the PATH)
set -eu
HERE=$(cd "$(dirname "$0")" && pwd)
HUUB_DIR=${HUUB_DIR:-$HERE/../huub}
MINIZINC=${MINIZINC:-minizinc}
OUT=$(mktemp -d)
trap 'rm -rf "$OUT"' EXIT

python3 -I "$HERE/enumerate.py" > "$HERE/enumerate_output.txt"
python3 -I "$HERE/enumerate.py" --latex --forced > "$HERE/solution_table.tex"

for m in fleet fleet_structural; do
  "$MINIZINC" -c --solver org.minizinc.mzn-fzn \
    -G "$HUUB_DIR/share/minizinc/huub" --fzn-format json --no-output-ozn \
    --output-fzn-to-file "$OUT/$m.fzn.json" "$HERE/$m.mzn"
done

python3 -I "$HERE/run_session.py" "$HUUB_DIR/target/release/huub" \
  "$OUT/fleet.fzn.json" "$HERE/session.txt" > "$HERE/huub_session.txt"
python3 -I "$HERE/run_session.py" "$HUUB_DIR/target/release/huub" \
  "$OUT/fleet_structural.fzn.json" "$HERE/session_structural.txt" > "$HERE/huub_structural.txt"

echo "regenerated: enumerate_output.txt solution_table.tex huub_session.txt huub_structural.txt"
