# Team-memory probe

Pre-registered on 2026-12-09 (`ISA.lock.json`, sha256 in `gates.py`).
**The binding run has not been executed. No number is claimed.**

The claim under test: for a member who already has their own learned library,
adding a teammate's lessons through the team's memory files raises the pass
rate on held-out tasks, without regressing what the member's own library
already solves. The comparison is TEAM against PERSONAL, not against no memory.

```bash
cd benchmarks
python -m terminal_bench.probe learn  --config kaos.yaml --library lib.db
python -m terminal_bench.probe freeze --library lib.db
python -m team_memory.probe build   --library lib.db --out team/   # no model calls
python -m team_memory.probe falsify                                # must print REJECT (G1)
python -m team_memory.probe run     --config kaos.yaml --out team/
python -m team_memory.probe verify  team/results.json
```

`build` splits the library's source tasks between two members (sorted by name,
alternating), has member A share through `kaos.harness.shared.share` into a git
repository, and has member B clone it and import with `shared.sync`. If any of
A's lessons does not arrive intact the run is VOID.

Log the run with `kaos experiment log` whatever the verdict. No retune-and-rerun.
