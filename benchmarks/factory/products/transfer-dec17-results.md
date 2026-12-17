# Private Factory evaluation, December 17

These 12 projects measure small, two-file changes. Six use Python and six use JavaScript. Four begin with incorrect code. The other eight start with empty modules. These results do not establish performance on a large repository or on a full application.

## Same local model

| Harness | Completed correctly | Without disputed predictions | Requested files passed in isolation | Median time | Total context and output tokens |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos Factory | 75.0% | 58.3% | 75.0% | 21.13 s | 90,113 |
| OpenHands | 58.3% | 58.3% | 91.7% | 46.13 s | 2,059,880 |
| OpenCode | 50.0% | 50.0% | 91.7% | 56.82 s | 1,898,439 |

Kaos finished faster and used less context on this set. Both competing harnesses left behind more working code. The difference matters if a developer can recover unfinished work.

- A **correct completion** required a successful exit within 180 seconds and 24 model calls, edits limited to the specified files, a syntax check, the project test and the hidden tests. Each harness had one attempt per task. A reviewable Kaos patch was applied only in a disposable checkout.
- **Without disputed predictions** excludes two correct Kaos submissions that needed explicit confirmation. The other systems have no Kaos prediction gate. This column measures that specific difference. It does not imply anyone merged or deployed a patch.
- **Requested files in isolation** counts working source copied into a clean project regardless of the exit status or extra files. Five OpenCode and three OpenHands runs had passing directories but exited unsuccessfully. One more OpenHands submission passed after excluding unrelated files. OpenCode exhausted its call limit six times and OpenHands four times. No local attempt timed out.
- Tokens include full prompt lengths on every call, including cached content. Generated tokens alone totaled 13,844 for Kaos, 38,727 for OpenHands and 19,313 for OpenCode. No API bill is inferred.

The [contracts](transfer_dec17.py) and candidate were frozen at `0dbcf83`. All reference implementations passed. Each deliberately incorrect implementation passed its visible check and failed a hidden check. The same local Qwen4-35B-A3B Q4_K_M weights, llama.cpp b13414, 32,768-token context, 4,096-token response limit, temperature zero and seed 42 served every attempt. Model files came from [ggml-org at revision 3491e7c](https://huggingface.co/ggml-org/Qwen4-35B-A3B-GGUF/tree/3491e7cd686ae33d406931faf76db98fc6cb9c06). Harness order rotated. No candidate saw reference implementations or withheld tests. See [reproduction instructions](README.md#private-qwen4-transfer-comparison).

## What failed in Kaos

| Task | Evidence |
| --- | --- |
| Overnight notifications | The implementation stopped counting at midnight. The planner also produced incorrect expectations. The withheld patch failed the independent test. |
| Limited transfers | A direct route caused an early return before a cheaper two-leg option was considered. All four generated checks passed. |
| Region arrivals | Six generated calls wrapped a flat coordinate list in an extra array. The withheld patch passed independently. After the run, the planner gained a correction that requires both a fixed tuple declaration and a matching project test. A model-free replay passed five distinct calls and removed one duplicate. This remains a failed first attempt. |

The soundtrack and device counter patches both passed independent testing but disagreed with one generated answer each. Both needed review. Neither disputed answer became an active check. No task triggered the targeted retry, so the comparison cannot measure the retry improvement.

## How useful were the tests?

Of 47 generated examples, 36 agreed with the independent reference, five gave a wrong answer and six could not run. The generated examples distinguished a correct reference from a deliberately broken one on four of 12 tasks. Coverage remains a limitation.

The optional [reference capture experiment](transfer_mutations.py) is separate. It starts from trusted code, which the agents did not have. The visible calls detected five of 11 temporary comparison changes. With nearby inputs they caught seven. After adding probes that set two inputs equal, they caught ten. These are development replays on the same controls. There were no eligible comparisons in five of the 12 directly targeted modules.

## Separate Claude Code baseline

Claude Code 2.1.337 with Opus 5.5 completed **12 of 12** correctly on the signed-in Max subscription. The median was 21.13 seconds and the total was 258.94 seconds. Each session had up to 180 seconds and 24 native turns. The 12 sessions used 90 turns. Claude reported 27,471 output tokens, 126 ordinary input tokens, 83,425 cache creation tokens and 669,558 cache reads. Those accounting categories are provider-specific.

Claude Code ran with restricted tools, no extra MCP connections and a fresh session for every task. It recorded 12 permission denials across the runs. All sessions returned success and used the requested model. This is a separate baseline. Both the model and the harness changed, so it does not tell us how Kaos would perform with Opus.

The initial directory check rejected every Claude Code run because the client created an empty `.claude/.cc-writes` directory. We replayed **all 48** workspaces offline with the same amendment. Empty directories are ignored. Extra files, links and changes to the tests or instructions are still disallowed. All 12 Claude Code submissions passed. All Qwen4 verdicts stayed the same. No extra model attempt was taken.

## Evidence

- [Original Qwen4 scores](transfer-dec17/scores.json) and [paired summary](transfer-dec17/report.json)
- [Native subscription run records before the directory correction](transfer-dec17/native.json) and [uniform regrade of all 48 attempts](transfer-dec17/regrade.json)
- [Planner checks and independently tested withheld patches](transfer-dec17/diagnostics.json) and [trusted reference probes](transfer-dec17/frozen-audit.json)

The next evaluation should check whether generated examples distinguish plausible alternative algorithms, especially when the first valid solution can be suboptimal. Test any improvement on new tasks before changing these numbers.
