# Kaos and OpenCode on 49 bug fixes

**Development retest · December 13, 2026**

We wanted to know whether Kaos could fix more bugs with fewer model calls and still leave useful regression tests. We ran both harnesses on the same local model, studied the failures, changed Kaos and reran it on the same tasks. The first time we ran the last 12 tasks, Kaos fixed six and OpenCode fixed seven. We used those failures to revise Kaos, so the retest measures progress on familiar problems.

## Final development retest

| Harness | Fixed | Protected | Seconds per fix | Estimated cents per fix | Model calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos | 98.0% | 77.6% | 8.28 | 0.1099 | 188 |
| OpenCode | 73.5% | 24.5% | 85.08 | 1.1860 | 654 |

Both harnesses fixed 35 of the 49 bugs. Kaos alone fixed 13 and OpenCode alone fixed one. Both protected 10 fixes, Kaos alone protected 28 and OpenCode alone protected two. Kaos used 90.3% less elapsed time per fix and 90.7% less estimated token cost. Both figures include failures. We reused all of OpenCode’s original runs, including the failures. Both harnesses ran against the same local Qwen3-Coder model.

**Fixed** means the agent finished successfully, passed the project’s tests and returned correct outputs on independent examples. **Protected** means the fix also left tests that failed on a separate faulty implementation and passed on the reference. Both percentages use all 49 tasks.

The tasks name the broken file and specify the desired behavior. These results cover small Python and JavaScript projects with a known test command. They do not establish performance on large repositories, bug discovery or other models.

## What happened on first attempts

The original 15 cases had already been used in development. Each subsequent group was reserved for a new comparison. Six of the last twelve projects came from the older branch-retention study and six were new. After seeing each group, we used the failures for development.

| Tasks and archived submissions | Kaos fixed | OpenCode fixed | Kaos protected | OpenCode protected | Time per fix in seconds (Kaos / OpenCode) | Estimated cents per fix (Kaos / OpenCode) |
| --- | ---: | ---: | ---: | ---: | ---: | ---: |
| [Original 15](initial/original/paired.json) | 100.0% | 93.3% | 100.0% | 26.7% | 3.31 / 50.18 | 0.0100 / 0.6443 |
| [Next 12](initial/transfer/paired.json) | 66.7% | 75.0% | 50.0% | 33.3% | 115.54 / 87.27 | 3.3950 / 1.3161 |
| [Next 10](revised/independent/paired.json) | 60.0% | 60.0% | 30.0% | 30.0% | 22.23 / 161.53 | 0.2524 / 2.4842 |
| [Final 12](confirmed/confirmation/paired.json) | 50.0% | 58.3% | 25.0% | 8.3% | 74.55 / 86.55 | 0.8184 / 0.9893 |

Across the 34 tasks first attempted after the original 15, Kaos fixed 58.8% and OpenCode fixed 64.7%. Kaos protected 35.3% and OpenCode protected 23.5%. Kaos averaged 75.25 seconds and 1.6792 cents per fix versus 107.29 seconds and 1.5307 cents for OpenCode. These first attempts span three different Kaos revisions. They show how this development process performed on new problems. They do not measure a single frozen release.

The ten-task comparison tied on fixes and protection. On the next twelve, Kaos was faster and cheaper per fix, but completed one fewer fix. The model sometimes wrote both an incorrect implementation and tests that repeated its mistake. Before a public claim, freeze the next release and run an independently selected set without adjusting it in response to the scores.

## What changed in Kaos

The previous run on the original 15 problems used 373 model calls. Two problems reached 60 calls each. Kaos now tries a short proposal when a developer names a small file with nearby tests and an approved runner. It falls back to the usual tools when the request requires exploration.

For supported single-function APIs, Kaos asks for a candidate and a separate reference calculation in fresh contexts. Both use the same model. It computes example outputs in temporary copies and writes ordinary assertions into the project. It checks that the old code fails and that the proposal passes. Kaos then repeats the checks twice on both versions before saving a verified rule. Matching answers from the same model can still be wrong.

Improvements include parsing nested arguments, recognizing qualified Python imports and bare JavaScript arrows, and handling repeated checks. The prompts now include guidance for precision, Unicode, ordering and state changes. That guidance was informed by the development failures. A saved regression rule is a test with a recorded runner and content hash.

One example escaped the original grader. A generated discount function rounded the discount before subtraction and failed 53 of 100 additional inputs. For scalar rounding tasks Kaos now checks adjacent integers within the observed range and, when applicable, examples on both sides of the ties-to-even distinction.

## The remaining miss and a separate follow-up

On the playlist task, the code calculated the correct playlist. The agent replaced the project’s unittest file with tests the configured runner did not discover. The run took 123.27 seconds and failed our completion rule.

The [separate follow-up](playlist-followup.json) on revision `ee27ab5` distinguishes a requirement to stop scanning a sequence from an instruction to stop editing. The new run preserved the project test, saved a verified check and passed all 100 additional inputs. Its check missed the separate gap-length fault. The follow-up is excluded from every comparison table.

## What memory recovered

Kaos stored 48 active checks. In a new session on an older branch that lacked the test files, it recovered 48 in isolated copies. The checks flagged 38 separate faults and raised 0 alerts on correct references. The replay used no model calls and left the missing files off the branch. It measures detection. It does not show that an agent would repair every detected fault.

The cross-harness protection score uses the same independent test for both. The offline recovery experiment uses Kaos’s local proof history. We did not score OpenCode on that internal mechanism.

## Extra validation

The full Python suite on the measured revision (`299e2fe`) passed 1,921 tests with three skips and five warnings. After the playlist follow-up (`ee27ab5`), 56 focused tests and 91 engine and regression tests passed with two skips. All seven website tests passed.

We generated 100 additional inputs per problem, including repeats, for 4,900 comparisons per harness. Each submission ran against its problem’s reference function. This measures output agreement for the code left on disk, including code from incomplete attempts. It does not change the primary grades.

| Harness | Matching outputs | Mismatches | Tasks with a mismatch |
| --- | ---: | ---: | ---: |
| Kaos | 100.00% | 0 | None |
| OpenCode | 91.37% | 423 | ledger, cart, inventory, invoice, releases, labels, builds, versions, cutoff, patches |

The ledger prompt allows two reasonable interpretations of accounts whose only transaction has a duplicate ID. The grader excludes them. We kept the task in the primary scores. Excluding that task gives the following results.

| Harness | Fixed | Protected | Seconds per fix | Estimated cents per fix | Model calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos | 97.9% | 77.1% | 8.37 | 0.1120 | 186 |
| OpenCode | 75.0% | 25.0% | 83.32 | 1.1511 | 633 |

## How we measured speed and cost

Both harnesses used a single Apple M5 Max, llama.cpp, Qwen3-Coder-30B-A3B-Instruct Q4_K_M, a 32K context, temperature zero, seed 42 and 4,096 tokens per generation. We ran OpenCode 1.19.6 in pure mode and Kaos in a native learning-enabled session with the project test command configured. Each attempt had a fresh home, project and cleared server slot. The original pairs alternated order. The retests ran only Kaos and reused the complete saved OpenCode submissions.

Each attempt had a 240-second limit. Total process time and tokens include failures and are divided by completed fixes. Full prompts count even when the server caches a prefix. Estimated cost uses $0.07 per million input tokens and $0.28 per million output tokens. Inference ran locally. Hardware, electricity, discounts and subscriptions are excluded.

OpenCode sometimes paused after its first model request. The model-only column sums server timings for completed calls, excluding CLI time, tools and gaps. Interrupted calls may be missing from this secondary timing. The primary time includes them.

| Harness | Full seconds per fix | From first request | Model only | Input tokens | Output tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos | 8.28 | 7.90 | 6.51 | 636,421 | 29,309 |
| OpenCode | 85.08 | 84.06 | 42.92 | 5,684,278 | 103,774 |

The measured application revision is `299e2fe` on `codex/verified-small-fixes`. The archived OpenCode controls came from the original paired runs on `92dbcf9`, `ecd944b` and `a536bce`. The archive contains all scored attempts. [See the code changes through the final follow-up](https://github.com/canivel/kaos/compare/1fae3fd...ee27ab5). Development probes were separate from scoring. Run `python3 summary.py` here to recompute the tables without executing submissions. Read the [grading protocol](../PAIRED.md) before replaying the submitted code in a disposable environment. The [recovery script](recovery.py) requires the original local project and session directories. We include the recorded outcomes, without local session databases.

## Results by task

Each row shows the most recent Kaos attempt and the original OpenCode control. Time and estimated cents in these rows are totals for that attempt. A protected row also counts as fixed. The links open each group’s submissions.

### [Original 15](verified/original/paired.json)

| Harness | Fixed | Protected | Seconds per fix | Estimated cents per fix | Model calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos | 100.0% | 100.0% | 3.96 | 0.0107 | 32 |
| OpenCode | 93.3% | 26.7% | 50.18 | 0.6443 | 163 |

| Task | Kaos | OpenCode | Seconds (Kaos / OpenCode) | Cents (Kaos / OpenCode) |
| --- | --- | --- | ---: | ---: |
| parking | Protected | Fixed | 2.40 / 37.03 | 0.0067 / 0.2655 |
| paging | Protected | Fixed | 9.49 / 35.18 | 0.0282 / 0.2156 |
| stock | Protected | Fixed | 3.15 / 52.96 | 0.0087 / 0.9603 |
| alerts | Protected | Fixed | 3.20 / 37.20 | 0.0072 / 0.2154 |
| cancels | Protected | Protected | 2.83 / 43.82 | 0.0082 / 0.5054 |
| seats | Protected | Fixed | 3.25 / 57.16 | 0.0074 / 0.9708 |
| search | Protected | Fixed | 3.21 / 36.87 | 0.0090 / 0.2635 |
| shipping | Protected | Fixed | 2.65 / 36.58 | 0.0060 / 0.2134 |
| payroll | Protected | Protected | 3.18 / 50.18 | 0.0089 / 0.7554 |
| captions | Protected | Fixed | 3.73 / 36.32 | 0.0097 / 0.2135 |
| windows | Protected | Protected | 4.92 / 46.52 | 0.0141 / 0.5727 |
| queue | Protected | Protected | 4.04 / 43.59 | 0.0099 / 0.5546 |
| ledger | Protected | Missed | 3.74 / 63.52 | 0.0110 / 1.2568 |
| cart | Protected | Fixed | 4.87 / 38.42 | 0.0132 / 0.2225 |
| bursts | Protected | Fixed | 4.66 / 87.15 | 0.0125 / 1.8356 |

### [Second group of 12](verified/transfer/paired.json)

| Harness | Fixed | Protected | Seconds per fix | Estimated cents per fix | Model calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos | 100.0% | 75.0% | 5.51 | 0.0169 | 30 |
| OpenCode | 75.0% | 33.3% | 87.27 | 1.3161 | 176 |

| Task | Kaos | OpenCode | Seconds (Kaos / OpenCode) | Cents (Kaos / OpenCode) |
| --- | --- | --- | ---: | ---: |
| inventory | Protected | Missed | 4.82 / 52.84 | 0.0177 / 0.6917 |
| rollout | Protected | Fixed | 3.88 / 62.76 | 0.0105 / 1.0918 |
| schedule | Protected | Fixed | 8.18 / 66.99 | 0.0252 / 1.0787 |
| invoice | Protected | Missed | 6.27 / 53.53 | 0.0213 / 1.0198 |
| pagination | Protected | Protected | 5.68 / 51.40 | 0.0184 / 0.5747 |
| messages | Protected | Fixed | 8.74 / 44.87 | 0.0247 / 0.5099 |
| allocations | Protected | Protected | 5.75 / 50.79 | 0.0186 / 0.5380 |
| expiry | Protected | Protected | 5.92 / 64.83 | 0.0177 / 1.0282 |
| dispatch | Fixed | Fixed | 4.64 / 45.93 | 0.0144 / 0.4045 |
| slugs | Fixed | Fixed | 4.14 / 45.09 | 0.0113 / 0.3971 |
| plans | Fixed | Protected | 2.85 / 48.59 | 0.0084 / 0.4601 |
| routing | Protected | Missed | 5.19 / 197.84 | 0.0145 / 4.0500 |

### [Third group of 10](verified/independent/paired.json)

| Harness | Fixed | Protected | Seconds per fix | Estimated cents per fix | Model calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos | 100.0% | 50.0% | 5.79 | 0.0185 | 25 |
| OpenCode | 60.0% | 30.0% | 161.53 | 2.4842 | 188 |

| Task | Kaos | OpenCode | Seconds (Kaos / OpenCode) | Cents (Kaos / OpenCode) |
| --- | --- | --- | ---: | ---: |
| throttle | Fixed | Fixed | 4.32 / 89.73 | 0.0156 / 1.3929 |
| releases | Fixed | Missed | 10.17 / 58.80 | 0.0341 / 0.7635 |
| metering | Protected | Protected | 3.68 / 73.72 | 0.0114 / 1.0664 |
| clip | Protected | Protected | 5.97 / 165.91 | 0.0176 / 2.9167 |
| overrides | Fixed | Protected | 6.58 / 138.88 | 0.0216 / 2.1052 |
| sessions | Fixed | Missed | 3.88 / 43.74 | 0.0111 / 0.3932 |
| streak | Protected | Missed | 7.35 / 240.06 | 0.0243 / 4.1804 |
| retries | Fixed | Missed | 4.90 / 46.62 | 0.0157 / 0.4577 |
| pool | Protected | Fixed | 4.95 / 66.49 | 0.0157 / 1.1148 |
| batching | Protected | Fixed | 6.14 / 45.21 | 0.0177 / 0.5142 |

### [Last group of 12](verified/confirmation/paired.json)

| Harness | Fixed | Protected | Seconds per fix | Estimated cents per fix | Model calls |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos | 91.7% | 75.0% | 19.46 | 0.4298 | 101 |
| OpenCode | 58.3% | 8.3% | 86.55 | 0.9893 | 127 |

| Task | Kaos | OpenCode | Seconds (Kaos / OpenCode) | Cents (Kaos / OpenCode) |
| --- | --- | --- | ---: | ---: |
| delivery | Protected | Fixed | 26.63 / 39.75 | 0.7196 / 0.3245 |
| backoff | Protected | Fixed | 2.81 / 40.20 | 0.0050 / 0.2699 |
| discount | Protected | Fixed | 3.71 / 42.40 | 0.0129 / 0.3240 |
| labels | Protected | Missed | 4.46 / 48.97 | 0.0127 / 0.6299 |
| playlist | Missed | Fixed | 123.27 / 73.76 | 3.8232 / 1.1893 |
| calendar | Protected | Fixed | 6.45 / 44.66 | 0.0173 / 0.3943 |
| builds | Protected | Missed | 7.97 / 55.63 | 0.0227 / 0.7953 |
| counters | Protected | Protected | 7.57 / 66.63 | 0.0222 / 0.8568 |
| versions | Protected | Missed | 9.63 / 50.49 | 0.0317 / 0.4238 |
| percentile | Fixed | Fixed | 6.52 / 51.66 | 0.0178 / 0.7794 |
| cutoff | Fixed | Missed | 8.13 / 42.55 | 0.0249 / 0.4443 |
| patches | Protected | Missed | 6.85 / 49.15 | 0.0175 / 0.4937 |
