# How often did each harness finish the project?

We measured 396 first attempts across four Kaos 4.0 development builds. Each harness received the same 132 small Python and JavaScript projects. All three ran the same local Qwen4-35B-A3B Q4_K_M model with up to 24 model calls and 180 seconds per project. The projects included new implementations and repairs. We rotated run order, cleared the model slot and started from the same project files.

**Kaos completed 109 projects.** OpenHands completed 75 and OpenCode completed 56. Kaos took a median of 21.1 seconds per attempt, including failed attempts.

| Harness | Completed | Median time | Calls per attempt | Files passed separately |
| --- | ---: | ---: | ---: | ---: |
| Kaos | **82.6%** | **21.1 s** | **6.8** | 82.6% |
| OpenHands | 56.8% | 38.4 s | 14.8 | **87.9%** |
| OpenCode | 42.4% | 47.4 s | 15.9 | 82.6% |

## What counts as a completion?

The harness must exit successfully, change only the requested files and pass the smoke test, project assertions and hidden tests. We applied Kaos patches awaiting review in a disposable copy. On 18 passing projects, a predicted answer still conflicted with the code. **91 of 132 projects (68.9%) passed without an unresolved prediction.** The competing harnesses have no equivalent prediction review in this test.

A worker can write correct code and then run out of calls. We separately copied the requested files into clean projects and ran the tests again, regardless of exit code. OpenHands led with 116 passing sets of files. Kaos and OpenCode each had 109. A withheld Kaos patch leaves the original files in the submission.

## Completions by trial

Each row links to the first attempts, implementation details and follow-up experiments. We excluded development reruns and later repairs from these totals.

| Trial | Projects | Kaos | OpenHands | OpenCode |
| --- | ---: | ---: | ---: | ---: |
| [Two-file implementations and repairs](../benchmarks/factory/products/frontier-results.md) | 24 | 91.7% | 50.0% | 33.3% |
| [State changes and competing choices](../benchmarks/factory/products/interaction-results.md) | 30 | 83.3% | 53.3% | 36.7% |
| [Requirements written in plain English](../benchmarks/factory/products/prose-results.md) | 36 | 86.1% | 52.8% | 47.2% |
| [Sequences and linked functions](../benchmarks/factory/products/sequence-results.md) | 42 | 73.8% | 66.7% | 47.6% |

## Model usage

| Harness | Model calls | Input tokens | Generated tokens |
| --- | ---: | ---: | ---: |
| Kaos | 894 | 1,386,614 | 167,807 |
| OpenHands | 1,956 | 21,155,299 | 339,209 |
| OpenCode | 2,101 | 21,429,705 | 212,398 |

The input count includes cached context. It cannot predict an API bill or subscription cost. Other processes ran on the same machine, so times describe these runs. We authored these tasks and improved Kaos between trials. The totals summarize development builds on this model. They are not an independent evaluation of the final installer or other models.

## How much can Kaos check without a model prediction?

On a separate set of [six linked-function tasks](../benchmarks/factory/products/linked-results.md), the new checks caught six seeded faults that the earlier version missed. We designed those projects around the supported relationships. On the broader 132-project collection, we replayed the project assertions alone with no planner answers. The resulting checks detected 46 of 132 seeded faults. The completion table above measures the entire harness, including its coding model.

## Check the numbers

Run the following from the repository root. The [report script](../benchmarks/factory/products/release_report.py) checks for duplicate projects, missing harnesses and inconsistent grades before calculating the totals from the saved records.

~~~sh
python benchmarks/factory/products/release_report.py
~~~

[Run the local benchmark](../benchmarks/factory/products/README.md) · [Read the smaller six-project follow-up](../benchmarks/factory/products/harness-study.md#fresh-comparison) · [Test linked functions](factory-examples.md#check-a-chain-of-functions)
