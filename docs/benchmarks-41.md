# Kaos 4.1 on five multi-file projects

We gave Kaos Factory, OpenCode 1.19.6 and OpenHands SDK 1.66.0 five new Python projects with six implementation files each. Every harness ran locally with Qwen4-35B-A3B-Q4_K_M.

| Harness | Correct on first attempt | Median active time | Uncached tokens across five projects |
| --- | ---: | ---: | ---: |
| Kaos Factory | 100% | 34.7 s | 71,195 |
| OpenCode | 80% | 46.8 s | 66,425 |
| OpenHands SDK | 80% | 56.2 s | 69,644 |

| Project | Kaos | OpenCode | OpenHands |
| --- | --- | --- | --- |
| Account for compressed files sharing a hash | Passed | Passed | Passed |
| Preserve routes when a city is removed | Passed | Passed | Passed |
| Mute overlapping subtitles | Passed | Failed | Failed |
| Count missing packets when a counter wraps | Passed | Passed | Passed |
| Choose refrigerated freight within capacity | Passed | Passed | Passed |

## Why one project changed the result

A subtitle covers ticks 1 through 3. Muting the interval [3, 3) covers no ticks, so the subtitle should remain visible. Both peer submissions removed it. All three handled a real overlap and a touching endpoint. Kaos already had a check for an empty interval from a previous scheduling problem. This was a new project testing transfer of that rule. The scheduling replay itself is excluded.

Each task accounts for 20 percentage points. The result shows one difference on this set and cannot establish a general ranking. Kaos used 92 model calls, OpenCode 74 and OpenHands 81. Total tokens including cache hits were 163,642, 722,515 and 855,914 respectively. The uncached count was higher for Kaos.

## Scoring

We also tracked exact workspace preservation. On the sensor project OpenCode left Python bytecode files. Its project code passed all behavioral checks. The original strict result was three successful projects for OpenCode. The functional comparison above counts four. We retained the original score separately. A failure to finish, changes to protected tests or a failed behavioral check still count as failures.

## Method


The tasks cover shared storage accounting, directed road retirement and bypasses, caption timelines, ring counters and refrigerated freight selection. None reuses the previous scheduling task. Each project contributes one verdict. One result moves the percentage by 20 points. No repeated attempts were selected.

All three harnesses saw the same project, file instructions, dependency order, smoke test and independent acceptance script. Kaos also received the order in structured Factory assignments and ran six workers with a final business review. The OpenCode CLI and OpenHands SDK received a single work request and could choose how to delegate. This comparison includes those orchestration differences. It does not measure autonomous planning or prove general superiority.

Each isolated trial used a fresh server with two 32,768-token lanes, temperature zero, seed 1841 and up to 4,096 output tokens per response. The harnesses kept their own stopping rules. No cumulative model budget was added. The peer adapter stops eight identical consecutive command and observation pairs. A stopped run counts as incomplete. Trials rotated the starting harness and used a 12-second cooldown. Kaos ran on the host in disposable workspaces. The peers ran in offline containers. A separate test suite also ran on this Mac, so timing is indicative.

A functional pass requires the harness to finish, preserve the original tests and source file set, and pass smoke, visible acceptance and hidden grading. Kaos must reach review. The hidden tests exercise eight groups of three interleaved instances per project, with 48 changes per group. A separate implementation checked all 3,188 hidden expected answers. The hidden assertions share state and are not independent benchmark tasks. The controls checked every reference and starter. An isolated replay checked each submitted archive and verified that all modules executed on passing runs.

Elapsed time includes adapter cleanup. Active time subtracts 15 seconds only for OpenCode trials with a recorded idle cleanup after the response. Neither time includes cold server startup, external grading or cooldown. Uncached tokens include generated output. Totals include unsuccessful attempts. No cost estimate is inferred from local tokens.


Median elapsed times including adapter cleanup were 34.7 seconds for Kaos, 61.8 for OpenCode and 56.2 for OpenHands.
