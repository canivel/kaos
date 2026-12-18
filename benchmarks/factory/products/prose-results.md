# Can Kaos turn ordinary requirements into reliable checks?

Private Kaos 4.0 trial, December 17, 2026. We ran 36 new Python and JavaScript projects with Kaos Factory, OpenHands, OpenCode and the previous Kaos build. We kept the tests and scores from the first 144 attempts separate from follow-up work.

## First attempts

| Harness | Completed | Requested files passed in isolation | Median time | Generated tokens | Total tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos | 86.1% | 86.1% | 21.57 s | 44,099 | 405,377 |
| OpenHands | 52.8% | 86.1% | 38.25 s | 84,395 | 5,712,740 |
| OpenCode | 47.2% | 88.9% | 47.25 s | 56,114 | 5,968,799 |
| Previous Kaos | 83.3% | 83.3% | 19.56 s | 41,842 | 391,330 |

Kaos completed 31 projects, OpenHands 19 and OpenCode 17. Kaos completed 14 projects OpenHands missed, and OpenHands completed two Kaos missed. Against OpenCode the split was 17 and three. The previous Kaos build completed 30 projects. The one extra completion was a seating task where the plans were identical. The earlier worker got stuck repeating a tool call. We cannot attribute that gain to the new checks.

A completed run had to exit successfully, stay within the requested files and pass the smoke, project and hidden tests. Kaos patches ready for review were applied in a disposable copy. Two successful runs still had disputed model predictions that require explicit approval to apply. **29 Kaos runs (80.6%) completed without this interruption.** The previous build also had 29. The other harnesses have no equivalent prediction decision in this test.

| Completion by area | State changes | Competing choices | Multiple functions | Repairs | New builds |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos | 66.7% | 100% | 91.7% | 77.8% | 94.4% |
| OpenHands | 41.7% | 41.7% | 75.0% | 44.4% | 61.1% |
| OpenCode | 50.0% | 50.0% | 41.7% | 38.9% | 55.6% |

Each area had 12 projects. There were 18 repairs and 18 new builds. We gave each harness the same project, model, 24-call limit and 180 seconds. No attempt timed out. OpenCode exhausted its calls with an unsuccessful exit 19 times and OpenHands 11 times. Fifteen of those OpenCode solutions and eight of those OpenHands solutions passed when we copied the requested files alone into a clean project. Two additional OpenHands submissions passed that way. **OpenCode led by one project on submitted code quality.** A withheld Kaos patch leaves the original files in the submission. We inspected each withheld patch separately.

## What the tests caught

Each project has a correct implementation and a copy with one deliberate fault. Both pass the visible test. Only the correct implementation passes the hidden tests. We credited a detection when a single proposed check passed on the correct implementation and failed on the faulty copy. A project with no usable plan counts as a miss. We measured generated-check detection for Kaos only.

| Kaos check set | State changes | Competing choices | Multiple functions | Overall |
| --- | ---: | ---: | ---: | ---: |
| Previous planner | 16.7% | 83.3% | 58.3% | 52.8% |
| Frozen first attempts | 16.7% | 83.3% | 50.0% | 50.0% |
| Revised checks replayed on the same plans | 41.7% | 83.3% | 91.7% | 72.2% |

The first version lost one detection on an environment label. It replaced an example with multiple underscores with one that had a single underscore. That let a function that replaced only the first underscore pass. The other 18 detections were the same. The earlier planner got 125 of 133 answers right. The frozen planner got 133 of 141 right. We also ran those 133 reference-confirmed checks on the files submitted by all three harnesses. None exposed an additional failure in a previously passing submission.

**Half the projects deliberately exercise supported language.** The other half test how far the behavior transfers to more open-ended requirements. Each project still gives the file names, function signatures and a visible example. On the 18 targeted projects the previous planner caught nine bugs, the frozen version eight and the follow-up replay 16. On the other 18, all three caught the same ten bugs. We have no evidence of a gain on that second group.

Running the frozen inference rules alone with empty example slots produced 43 checks across 16 projects. All 43 agreed with the references. They exposed 13 faults, including incorrect handling of zero limits and batches in reverse order. During an actual build the planner and the inferred checks share three slots per assignment. That explains why some valid checks never ran.

## When Kaos stopped

Three withheld patches passed every original test in isolated replay. The model miscalculated a cash deficit, repeated page visits and transit savings. All three mistakes involved the output of a second function. The previous build withheld the same three projects. Two of those previous patches passed in isolation and the page implementation also failed a hidden test. A fourth project failed to produce a plan. A fifth failed the project test for circular bit runs even after a retry.

The development runs used five projects from the [earlier trial](interaction-results.md). Two correct patches previously blocked by wrong predictions passed after screening. A text cleanup task passed with a dispute. A ticket allocator and a snapshot lookup still failed. After Kaos identified the changed argument and supplied a brief repair hint, both passed with one retry. These runs used known projects.

## Changes after the comparison

The revised planner prioritizes checks that exercise several parts of a documented rule together. For example, a batch can be reordered and contain the same query twice. Case conversion and separator replacement can be tested in the same string. Where signed integers are explicitly allowed, Kaos tests negative values and zero. A documented reduction can use a helper's project-confirmed result to check the caller. For example, changes of 4, −7 and 5 produce balances of 4, −3 and 2. The largest deficit is 3. The model had guessed 7.

Replaying the original plans changed nine sets of checks. Across all 36 projects, 134 of 141 proposed answers now agreed with the reference. The revised checks caught 26 seeded bugs, including all 19 that the previous build caught. This replay measures detection on known projects. It cannot predict the next first-attempt score.

We ran the nine affected projects again with new plans, plus the circular bit problem. All ten generated a check that detected the seeded fault. Eight completed. The cash deficit patch passed without a dispute. Two other unnecessary blocks, on page visits and transit savings, remain unresolved. Neither had a changed plan in the replay. A single project assertion about a helper often leaves too little evidence to decide what its caller should return on a different input.

We followed the two failed builds through repair.

- **Missing file.** In the rerun of the URL formatter the planner assigned only one of two requested files. Factory now checks a partial single-worker assignment against the user's explicit file list and the matching interfaces in the named document. It leaves conflicting or ambiguous requests alone. The next run passed.
- **Wrong early return.** The circular bit counter returned zero when the first group contained zeros, even when later groups contained ones. Checking the project assertion on a temporary repair caught the repeated failure. A generic retry still failed. A line-specific hint fixed the early return but a generated check then caught a maximum taken over an empty slice. After adding an empty-collection reminder to that hint, the next run passed. An offline test checked both functions on all 131,071 binary strings of lengths zero through 16. It compared adjacent groups with Python's `groupby` and the circular maximum with the longest substring of ones in two copies of the input, capped at the input length.

The line hint is a static observation about a Python conditional. It cannot establish which branch executed. Factory sends no captured output to the worker. The extra verification uses an existing draft opportunity inside the opt-in retry. It does not increase the call limit. Factory also requires stronger evidence of independence before permuting a batch. Asking for one answer per request alone permits stateful processing.

## How to interpret the comparison

The first-attempt Kaos code was `2d328ae` and the suite was frozen at `1baf30e`. The previous build was `ec573d8`. Selection changes were in `3695a22` and the final repair changes in `8cc9c98`. Follow-up trials used projects we had already inspected. We did not replace any first-attempt scores or rerun the entire comparison on the final code.

We used OpenCode 1.19.6 and OpenHands SDK and tools 1.66.0. All runs used a local Qwen4-35B-A3B Q4_K_M model, a single server slot, temperature zero and seed 42. We rotated the order of the three current harnesses, then ran the previous build separately. Each attempt had its own project directory. Local inference incurred no hosted API charges. Total tokens include cached prompt content. Regression tests ran during part of the comparison. Timing and model output can vary between runs.

These small, two-file projects test Python and JavaScript. The benchmark measures completion within a fixed budget and correctness against the supplied tests. It does not establish general superiority, production bug detection rates or the effect of a larger call allowance. A useful next trial would vary the wording and include stateful interactions in which a caller changes how a helper's output is used.

## Validation

The Factory, harness and benchmark regression suite passed 760 tests. The final focused run passed 105 tests, overlapping the broader suite. Two additional tests reconstructed the scores and verified that we reran every changed plan. All 18 website tests passed. The desktop planning smoke test covered worker counts, dependencies, consent, plan-only operation and the phone layout. These checks ran locally. We did not publish 4.0.

## Evidence

- [Reproduction steps](README.md#private-36-project-language-comparison) and [projects and controls](prose.py)
- [108 first attempts](prose-results/scores.json), [matched report](prose-results/results.json) and [36 earlier-build attempts](prose-results/baseline.json)
- [Earlier check audit](prose-results/prior.json), [first-attempt audit](prose-results/analysis.json), [reference-confirmed tests across submissions](prose-results/proposal_grade.json) and [isolated inference](prose-results/isolated.json)
- [Development cases](prose-results/dev.json) and [two earlier repairs](prose-results/correction.json)
- [Changed plans](prose-results/replay.json), [ten reruns](prose-results/confirmation.json), [two follow-ups](prose-results/final-pair.json), [branch diagnosis](prose-results/branch-check.json) and [final circular run](prose-results/guard-check.json)
