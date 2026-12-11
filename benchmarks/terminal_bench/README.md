# Terminal-Bench probe — does KAOS's learned library help the harness?

> **Retired unrun on 2026-12-10.** No binding trial was executed and no result
> exists. `learn` and `run` refuse this lock; `falsify` and `verify` still work.
> Running the code showed the design would not measure its claim:
>
> 1. The lock caps the rendered library at 6,000 characters. A library learned
>    on 89 development tasks holds far more, so `FULL` would have been handed
>    the newest ~49 of ~267 lessons (from 17 tasks), cut mid-line, while all of
>    them were recorded as applied.
> 2. The learn pass writes its lessons before a trial is graded, so lessons
>    from failed trials enter the library as-is.
> 3. The benchmark agent changed after registration (completion check,
>    reviewer, time handling) and none of that had been measured.
>
> Twelve held-out tasks were started once with Haiku on 2026-12-08 (ten were
> scored) to find harness faults; a new lock has to name them as seen
> ([`dev/split.json`](dev/split.json)). A new probe gets a new lock and
> a new hash after the development comparisons in [`dev/`](dev/README.md);
> this lock is never edited.

Pre-registered and hash-locked (`ISA.lock.json`, sha256 in `gates.py`).
Editing the lock after registration makes the harness refuse to run.

**Claim under test.** A memory library that KAOS learns on *development*
tasks, injected read-only, raises the KAOS harness pass rate on *held-out*
Terminal-Bench tasks without regressing tasks the bare harness already solves.

| Arm | What runs |
| --- | --- |
| `B0` | the bare KAOS harness, learning off |
| `FULL` | the same harness with the frozen development library injected |

| Gate | Kind | Rule |
| --- | --- | --- |
| G0 | sanity (VOID) | same task set in both arms, ≥ 30 tasks, ≥ 3 valid samples per task, B0 pass rate ≥ 0.05, exactly one library hash, B0 ran with memory off |
| G1 | kill | FULL − B0 ≥ +0.03 mean task pass rate **and** the paired task-level bootstrap 95% CI lower bound > 0 |
| G2 | kill | the library cites no held-out task |
| G3 | kill | FULL still passes ≥ 90% of the tasks B0 passes in a majority of samples |

## Requirements

- `kaos-harness` and `harbor` in one environment (`uv run --with harbor ...`)
- Docker with the `docker compose` plugin
- a `kaos.yaml` with model providers. The agent is
  `kaos.harness.harbor_agent:KaosAgent`: the KAOS loop runs on the host and
  its tools execute inside the task container.

## Run it

```bash
cd benchmarks
# 0. gate-first self-test: FULL := B0 must be REJECTed on G1
uv run python -m terminal_bench.probe falsify

# 1. learn on DEVELOPMENT tasks only (proposals land pending in lib.db)
uv run --with harbor python -m terminal_bench.probe learn --config ../kaos.yaml --library lib.db

# 2. freeze: accept every proposal as-is, write lib.db.manifest.json
uv run python -m terminal_bench.probe freeze --library lib.db

# 3. the binding run on held-out tasks, both arms, k=5
uv run --with harbor python -m terminal_bench.probe run --config ../kaos.yaml --library lib.db --out results

# 4. re-derive the verdict from the saved per-trial labels, then journal it
uv run python -m terminal_bench.probe verify results/results.json
uv run kaos experiment log ...
```

Every trial writes its own `kaos.db` (the full journal) and `kaos_run.json`
under the Harbor trial's agent log directory, so a scored run can be
published and audited end to end.

## Status

| Step | State |
| --- | --- |
| Agent adapter | working; scored 1.0 on a local smoke task through Harbor + Docker in all three arms (`off`, `learn`, `frozen`) |
| Falsification self-test | passes: `REJECT: kill gate(s) failed: G1` |
| Development library | **not built** |
| Binding run | **never run** — the lock was retired on 2026-12-10 (see the top of this page) |

No Terminal-Bench score is claimed anywhere until step 3 has run and its
verdict is logged. REJECT and VOID are publishable outcomes.

## Rules that do not bend

- The `learn` arm is for the development dataset only.
- The library is frozen before the first held-out trial; `run` refuses a
  library whose rendered hash differs from its manifest, and refuses an empty one.
- Nothing learns during a scored run (`learning` is off in both arms).
- No retune-and-rerun. A new idea is a new lock and a new hash.
