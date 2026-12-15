# Development benchmark for Kaos 3.9

The Swarm workers completed more of the small assignments than in the previous run. Factory with automatic learning completed two fewer variants and used 7.0% more tokens per successful fix. We are holding the release for more testing.

## What counted as a fix

For each assignment, the model had to edit the requested Python file and create the named test. Both the local test suite and separate examples had to pass. Changing any other file counted as a failure. A passing test written by the model alone was insufficient.

Each row covers the same 40 features across eight generated projects. Each feature had three starting implementations that returned `None`, `0` or `[]`. That gives 120 attempts per workflow. The three variants share the same requirement.

| Workflow | Successful fixes | Median time per attempt | Tokens per successful fix |
| --- | ---: | ---: | ---: |
| Swarm 3.7.1 | 5.0% (6) | 154.4 s | 468,826 |
| Swarm preview | 78.3% (94) | 42.5 s | Incomplete usage |
| Factory 3.8 with automatic learning | 73.3% (88) | 63.3 s | 5,041 |
| Factory preview with automatic learning | 71.7% (86) | 37.1 s | 5,394 |

Tokens include all attempts, including failures, divided by successful fixes. One Swarm model request failed without complete usage. The attempt counts as a failure. The [earlier run](README.md) also measured Factory with learning turned off. It passed 85.0%. Disabling learning changes how Factory drafts patches, so that result cannot isolate the effect of replaying checks.

## Where the results changed

- Swarm passed 88 additional variants and lost none. The change was +73.3 percentage points. The 95% interval was +58.3 to +85.8 points. Swarm can keep a small source edit and its test together, leaving more of its eight calls for implementation.
- Factory gained nine variants and lost eleven. The change was −1.7 points with an interval of −10.8 to +7.5. Thirteen locally verified patches failed the separate examples or file requirements. The earlier run had nineteen.
- We resampled projects in pairs 10,000 times with replacement, keeping each project’s tasks and variants together. With only eight projects the intervals are approximate. They do not account for changes in machine load or model service availability.

## Would a teammate catch the bug?

Factory produced a working fix and saved a check in 75 of 120 attempts (62.5%). We took those fixes into fresh clones, first with working code and then with the original stub restored. Team import caught all 75 returning faults and flagged none of the working versions. The earlier run covered 77 of 120 attempts (64.2%).

The control clone had the same files and no imported checks. Its automatic scanner raised no alerts. Both clones still had the tests on disk. This measures automatic replay of a known fault. It tells us nothing about whether a full test run would have caught the fault or whether a different defect would trigger the check.

## Conditions

The 240 preview attempts used the [same matrix](matrix.py) and local Qwen3.8 27B MLX 4-bit, temperature zero, with thinking disabled. Each attempt had up to eight model calls and 480 seconds. Four concurrent jobs shared an Apple silicon Mac with other work. We restarted the model server every 20 attempts. The preview used Kaos `e39a0d5` with `team.py`, `focused.py` and `consensus.py` from `fb0de92` under `kaos/harness`.

We compared these runs with [stored observations](feature-results.jsonl) from earlier builds. The tasks were familiar and the runs happened at different times under different loads. A lower median here does not establish a speedup. We still need fresh feature requests, mixed models, independent review and a concurrent baseline before making a release decision. This experiment only tested Kaos.

## Call matching

The [call matcher exercise](call_replay.py) compares the original exact text rule with a qualified call rule for `client.save(photo)` across 16 file extensions. For each extension we saved and decoded the check through the team schema, then tested four variations of the old call and five clean snippets.

| Matcher | Old calls identified | Clean examples flagged |
| --- | ---: | ---: |
| Exact text | 50% (32 of 64) | 80% (64 of 80) |
| Qualified calls after revision | 100% (64 of 64) | 0% (0 of 80) |

The first implementation detected 49 calls and incorrectly flagged six comments at the end of files. We fixed handling of line breaks and comments and reran the same examples. These are development fixtures. The snippets share the same names and are not compiled applications. The result does not estimate false alarms in real repositories. In particular, two objects with the same name may have unrelated types. Reproduce with `PYTHONPATH=. python benchmarks/factory/call_replay.py` from the repository root.

## Why a second draft did not solve the problem

We selected three difficult assignments after seeing the first results. They covered a purchase balance, a transit wait and a podcast skip. We ran both workflows on three variants per task, 18 attempts per follow-up. The selected cases are excluded from the headline comparison as retries. The original attempts remain in the table above.

| Version on the same nine variants per workflow | Factory successes | Swarm successes |
| --- | ---: | ---: |
| Original preview | 0 | 5 |
| Reconsider the draft, `f484c40` | 3 | 3 |
| Start a fresh draft, `c0f0c42` | 2 | 2 |

Both follow-ups distinguished filenames like `wait.py` and `skip.py` from instructions to wait or skip an edit. On a small Python stub, a missing required input could trigger an extra model call. One retry included the earlier draft, while the other started over with the request and the missing input name. Only a subset of attempts triggered that extra call. We saw different outcomes even on tasks where the retry did not run. These small, selected retests cannot isolate the effect of the prompt.

Neither strategy solved any of the six purchase-balance attempts per follow-up. One draft ignored the initial balance. Another used it but treated a list of purchases as a single number. The requirement did not give an example of the input shape. Independent examples exposed the errors.

We kept the filename fix. The current branch flags unused arguments in worker notes for a reviewer and skips the speculative second call. The full matrix has not been rerun on that revision. See [how to add an independent example](../../docs/factory-39.md#review-a-passing-patch-that-ignores-an-argument).

## Recalculate the scores

The saved observations include successes and failures. They omit source code, prompts and machine paths. Run these commands from the repository root with the development environment active.

```sh
cd benchmarks/factory
python paired.py factory-preview.jsonl --transfer factory-preview-transfer.jsonl \
  --followup focused-followup.jsonl --redraft focused-redraft.jsonl | diff - preview-summary.json
```

An empty diff means the observations reproduce the [summary](preview-summary.json). The script rejects missing or duplicate task pairs. See the [240 attempts](factory-preview.jsonl), [team replays](factory-preview-transfer.jsonl), [first retry](focused-followup.jsonl), [second retry](focused-redraft.jsonl) and [earlier observations](feature-results.jsonl).
