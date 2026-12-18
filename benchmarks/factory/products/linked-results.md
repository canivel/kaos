# Testing calls across functions in Kaos 4.0

A project asks for `display(raw)` to return `zone(level(trimmed(raw)))`. Tests already establish three facts. Trimming `" 100 "` gives `"100"`, converting it gives `100`, and the zone at 100 is `"high"`. Kaos can now check that `display(" 100 ")` returns `"high"`. Subtracting one before the last call breaks the result even though all three helpers still pass their own tests.

Kaos matches the named calls to literal examples in the project. It never evaluates the requirement text. When a link is missing or the same input has conflicting answers, the join produces no check. The [randomized test](test_linked_contracts.py) varies names, call order, parameters, shared inputs and depth over 500 trees. It also removes a fact and adds a contradiction in separate tests of each tree.

## How often did an independent check catch the fault?

Each [project](linked_contracts.py) has a working reference and a deliberately broken caller. Both pass the visible examples. Only the reference passes the hidden suite. We withheld all model predictions from this comparison.

| Version | Correct checks | Seeded faults caught |
| --- | ---: | ---: |
| [Earlier build 210d34f](linked-results/prior-isolated.json) | 6 of 6 | 0% |
| [Kaos 4.0 candidate 9bbe22e](linked-results/release-isolated.json) | 10 of 10 | 100% |

We chose these six Python and JavaScript projects to exercise chains, branches and repeated actions. They measure support for those patterns. To check how often this works elsewhere, we [replayed the 132 earlier projects](linked-results/project-only.json) with the same restriction. All 125 generated checks agreed with the reference. They caught 46 of 132 seeded faults (34.8%). A correct check can still miss the fault if it never exercises the failing input.

## First attempts with a coding model

All three harnesses used the same six fresh projects and local Qwen4-35B-A3B Q4_K_M, temperature zero and seed 42. Each got up to 24 calls and 180 seconds. We rotated their order on one model slot. Regression tests were running on the same Mac, so timing is descriptive. Counts include cached context.

| Harness | Completed | Files passed separately | Median time | Total calls | Input tokens | Generated tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Kaos 9bbe22e | 83.3% | 83.3% | 20.9 s | 37 | 56,441 | 6,230 |
| OpenHands SDK 1.66.0 | 50.0% | 83.3% | 43.5 s | 89 | 1,041,242 | 15,072 |
| OpenCode 1.19.6 | 50.0% | 83.3% | 37.7 s | 90 | 932,242 | 9,181 |

Kaos completed five projects. Four passed without a disputed prediction. The light sensor project passed the tests but needed review of a model prediction about trimming. Both other harnesses reached the call limit on two projects with correct files. All three missed the string transformation task. Its wording about dropping from an empty string was ambiguous. The Kaos patch also failed the visible example that appends an ordinary character, so Factory withheld it. We kept all first attempts in the totals.

A completion needs a successful exit, changes within scope, and passing smoke, project and hidden tests. We applied proposed Kaos patches in disposable copies for grading. The separate file test copies the requested files into a clean project regardless of exit status.

[First attempts](linked-results/scores.json) · [Kaos prediction audit](linked-results/analysis.json) · [Four larger trials](../../../docs/benchmarks-4.md)

## Reproduce

Use the [isolated Mac setup](README.md#private-qwen4-transfer-comparison) with a fresh `RUN` directory. Run the commands from the repository root on the release tag. Only the matched trial requires the inference server.

~~~sh
P=benchmarks/factory/products
python "$P/linked_contracts.py" --controls
python "$P/replay_interactions.py" isolate --linked
python "$P/linked_contracts.py" "$RUN/matched"
python "$P/linked_contracts.py" "$RUN/matched" --report
python "$P/decision_audit.py" --linked "$RUN/matched"
~~~

For the broader project-only replay, run the second command with `--frontiers`, with no suite flag, with `--prose` and with `--sequences`. Sum the `distinguishes_fault` flags across those four files.
