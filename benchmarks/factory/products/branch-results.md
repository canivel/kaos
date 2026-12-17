# Factory on 18 new projects

Private Kaos 4.0 evaluation, December 17. We compared three harnesses using the same local Qwen4 model on nine repairs and nine new implementations. Each project had two source files. Nine used Python and nine used JavaScript.

**Kaos passed the original tests on 16 projects. Twelve needed no decision about a disputed prediction.** A later check found a real bug in one of the four disputed patches. Applying that extra check to the requested files from all three harnesses left Kaos with 15 passing projects and the other two with 14 each.

## First attempts

| Harness | Completed | Completed without a disputed prediction | Requested files passed | Median time | Generated tokens | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| Kaos Factory | 88.9% | 66.7% | 88.9% | 25.28 s | 24,676 | 221,244 |
| OpenHands | 44.4% | 44.4% | 77.8% | 44.91 s | 51,225 | 3,037,846 |
| OpenCode | 38.9% | 38.9% | 77.8% | 50.43 s | 39,195 | 3,175,553 |

- **Completed** means the harness exited successfully within 180 seconds and 24 model calls, changed only the two requested files and passed smoke, project and hidden tests. Reviewable patches were applied in disposable copies. A disputed prediction still requires explicit confirmation in Kaos.
- **Without a disputed prediction** removes the four Kaos completions waiting for that decision. The other harnesses have no equivalent prediction gate.
- **Requested files passed** counts the two source files in isolation, including runs with an unsuccessful exit. Seven OpenCode runs and six OpenHands runs left working files after an unsuccessful exit. OpenCode used all 24 calls on ten unsuccessful runs and OpenHands on seven. No run timed out.
- **Total tokens** counts full prompts, including cached context, plus generated output. These are local inference counts. They do not establish a price. Kaos took 127 model calls, OpenHands 267 and OpenCode 304.

Kaos finished ten projects that OpenCode missed. OpenCode finished one that Kaos missed. Against OpenHands the corresponding counts were nine and one. All three missed the staffing task. Kaos completed seven repairs and all nine new implementations. OpenHands completed five repairs and three new implementations. OpenCode completed three repairs and four new implementations.

## What the original score missed

For the mapping project, return neighboring cells in row-major order. At the center of a full three-by-three grid, that means up, left, right, down. Kaos returned up, down, left, right. The hidden test had no land below the center. It could not distinguish the two answers. The generated check did, and Factory requested review.

We independently checked the 72 proposed answers against the reference code and replayed the 68 confirmed answers against each harness's requested files. The mapping error was the only new failure among previously passing sources. **The supplemental source results were Kaos 83.3%, OpenHands 77.8% and OpenCode 77.8%.** These extra inputs came from Kaos after planning. The original scores above remain unchanged.

## How often did the checks expose a bug?

Each project had a reference implementation and a second copy with one deliberately introduced bug. All 18 faulty copies passed the visible checks and failed the hidden tests. We counted detection only when a proposed check passed the reference and failed the faulty copy.

**94.4% of the predicted answers were right, but they caught only 33.3% of the seeded bugs.** The six detections covered color rounding, splitting cents, dependency cycles, timestamp collisions, edit conflicts and packet deduplication.

| Cause of a miss | Example |
| --- | --- |
| A function had no new example | On four projects, the three-example limit and duplicate filtering left tests only for the first function. |
| A case stopped short of the boundary | The packing tests used two full crates. They never added two smaller items whose sum exactly filled one crate. |
| A predicted answer was wrong | The best-period example expected a single day, even though two consecutive profitable days gave a higher total. |
| The input could not distinguish competing choices | The word segmentation example had only one possible decomposition. It never exercised the tie rule. |

Seeded bugs measure check quality separately from the mistakes made by a coding agent. In the staffing project, the generated check caught a real implementation bug when one shift ended as another began. The independent seeded bug concerned which peak time to return. The same check missed that separate bug.

## Changes and follow-up tests

Before running the 18 projects, we tested on the [previous nine](decision-results.md). Choosing cases per function and repairing corroborated record nesting increased detection from two to six seeded bugs. Correct predictions rose from 21 of 27 to 31 of 33. All nine patches passed the original tests, seven without a disputed prediction. Median time increased from 21.02 to 23.22 seconds. Total tokens increased from 98,999 to 127,470.

We also replayed the old ballot patch with the exact wrong prediction. The old function returned an empty list for every input. A project assertion disproved that constant. Factory sent the patch to review, refused automatic application and saved no disputed answer.

The following changes came **after** the 18-project run.

- The payment project passed the hidden tests but a predicted intermediate result was wrong. In an isolated copy, the project assertion passed twice with the patch and failed twice with only the helper restored. The follow-up build requires human review instead of withholding the entire patch. It still refuses to learn the disputed answer.
- An explicit return-order check blocked the faulty mapping patch in a repeat. It needs the same values in the wrong order and a clearly stated ordering rule.
- On the six single-worker plans, we recovered the same original selections and tested sharing three slots across exports. Coverage of both functions went from two projects to six. Correct answers went from 15 of 16 to 16 of 18. Both selections detected two seeded faults. The revised selection made one additional wrong prediction.
- For optional regression capture on approved reference implementations, we tried repeated keys and boundaries between observed values. Across 39 trusted projects the number of seeded faults exposed rose from 11 to 13. The two gains were on older projects. Detection on the 18 new projects stayed at three. Both versions detected 27 of 39 temporary comparison changes. These experiments require an existing trusted implementation and cannot measure first-build correctness.

We replayed the 18 saved Kaos patches with their original assignments and the revised checks, without asking a worker to write code again. The revised checks blocked both known incorrect patches, staffing and mapping. Twelve patches reached review without a prediction dispute and four required a decision, including payment splitting. The extra wrong prediction affected a patch that already required review. It caused no new block. This replay does not replace a first attempt on fresh projects.

[Example selection comparison](branch-results/share-result.json) · [Patch replay](branch-results/repeat.json)

## Reproduce and inspect

Factory was frozen at `d7b886c` and the [18 projects](branches.py) at `a309da5`. Each task ran once per harness with rotating order. The same Qwen4-35B-A3B Q4_K_M weights ran locally under llama.cpp b13414. Hidden tests, reference answers and fault variants stayed outside the project. Each project changes the percentage by 5.6 points. These small synthetic tasks cannot establish how a harness will perform on a whole production repository.

[Run instructions](README.md#private-18-project-comparison) · [Per-attempt scores](branch-results/scores.json) · [Paired outcomes](branch-results/results.json) · [Check audit](branch-results/analysis.json) · [Supplemental replay](branch-results/proposal_grade.json) · [Development plans](branch-results/development-plans.json) · [Development runs](branch-results/replay.json) · [Development check audit](branch-results/replay-audit.json) · [Trusted capture](branch-results/trusted-capture.json)
