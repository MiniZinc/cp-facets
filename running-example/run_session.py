#!/usr/bin/env python3
"""Drive `huub facet` through the running example's storyline and print a
transcript with each command echoed.

usage: run_session.py <huub-binary> <fleet.fzn.json> [session-file]

The session file lists one REPL command per line ('#' starts a comment that is
echoed into the transcript as a section heading). Defaults to session.txt next
to this script.
"""
import pathlib, subprocess, sys

huub, fzn = sys.argv[1], sys.argv[2]
script = pathlib.Path(sys.argv[3] if len(sys.argv) > 3 else
                      pathlib.Path(__file__).with_name("session.txt"))

items = []  # (kind, text)
for line in script.read_text().splitlines():
    line = line.rstrip()
    if not line:
        continue
    items.append(("comment" if line.startswith("#") else "cmd", line))

cmds = [t for k, t in items if k == "cmd"] + ["quit"]
out = subprocess.run([huub, "facet", fzn], input="\n".join(cmds) + "\n",
                     capture_output=True, text=True).stdout
chunks = out.split("facet> ")
print(chunks[0].rstrip())          # banner
replies = iter(chunks[1:])
for kind, text in items:
    if kind == "comment":
        print(f"\n{text}")
    else:
        print(f"facet> {text}")
        reply = next(replies, "").rstrip()
        # drop the machine-readable %%% lines meant for the web UI
        reply = "\n".join(l for l in reply.splitlines() if not l.startswith("%%%"))
        if reply:
            print(reply)
