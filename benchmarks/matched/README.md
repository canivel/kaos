# Fifteen bug fixes on one local model

See the [later 49-task Kaos and OpenCode retest](paired-results/README.md) for the revised harness and first attempts on 34 additional tasks.

## Results

[The first run](results.json) covers one attempt per harness on all 15 tasks. Kaos ran from [f7603bd](https://github.com/canivel/kaos/commit/f7603bd), before the follow-up changes. We committed the [protocol](https://github.com/canivel/kaos/tree/fc38c64/benchmarks/matched) before scoring.

| Harness | Fixed | Correct code | Regression caught | Time per fix | Est. cost per fix |
| --- | ---: | ---: | ---: | ---: | ---: |
| OpenCode | 93.3% | 93.3% | 40% | 52.1 s | 0.64¢ |
| Kaos | 80% | 80% | 73.3% | 85.8 s | 1.86¢ |
| Claude Code | 73.3% | 80% | 40% | 64.3 s | 1.19¢ |
| Codex CLI | 73.3% | 80% | 40% | 89.3 s | 2.55¢ |
| OpenHands SDK | 73.3% | 86.7% | 13.3% | 60.8 s | 1.52¢ |

OpenCode finished the most fixes and had the lowest time and estimated cost per fix. Kaos led on regression protection. On 73.3% of the tasks, it completed the fix and left tests that rejected a known fault and accepted a reference solution. The next highest rate was 40%.

“Correct code” includes submissions that passed both sets of checks even if the agent stopped early. Each percentage uses all 15 tasks. The ledger prompt was ambiguous and all five missed it.

“Fixed” requires a completed run and passing code. “Regression caught” is an additional analysis of the submitted tests. For each completed fix, we replaced the implementation with a known faulty one and then a reference solution. The tests had to fail on the former and pass on the latter. A test can reject a reference solution for a behavior outside the task. For example, the booking reference assumes nonempty bookings. This measure is distinct from [fix retention in a fresh session](../branch_retention/README.md).

### Sensitivity to the ledger prompt

The prompt asked to count each transaction ID once and include zero balances. The grader omitted accounts that appeared only on duplicate transactions. Returning such an account with a zero balance is also a reasonable reading. Here are the same metrics on the other 14 tasks. We retained the ledger task in the primary scores.

| Harness | Fixed | Correct code | Regression caught | Time per fix | Est. cost per fix |
| --- | ---: | ---: | ---: | ---: | ---: |
| OpenCode | 100% | 100% | 42.9% | 46.0 s | 0.52¢ |
| Kaos | 85.7% | 85.7% | 78.6% | 80.7 s | 1.77¢ |
| Claude Code | 78.6% | 85.7% | 42.9% | 57.2 s | 1.05¢ |
| Codex CLI | 78.6% | 85.7% | 42.9% | 67.5 s | 1.95¢ |
| OpenHands SDK | 78.6% | 92.9% | 14.3% | 57.5 s | 1.43¢ |

### Retest of the original Kaos failure

The earlier [Qwen3.8 27B comparison](../branch_retention/README.md#first-request) missed the booking problem. The model kept editing the same comparison. Kaos now asks the model to write the test first, calculate values around the boundary and use explicit intermediate quantities. If the project tests still fail after a repeated sequence of tool calls, it can try one bounded repair.

On the [12-project retest](kaos-retest.json), completed fixes rose from 91.7% to 100%. We used the missed task during development. This is a same-task retest, separate from the Qwen3-Coder leaderboard. We used the same MLX Qwen3.8 27B 4-bit model, no thinking, temperature zero, a 32K context and a five-minute limit per request. Eleven fixes also produced validated regression checks. The payroll test passed but its failing assertion labels started with digits. Kaos now accepts those labels.

## Protocol

Compare Kaos, Codex CLI, Claude Code, OpenHands SDK and OpenCode on one Apple M5 Max. Use the same Qwen3-Coder-30B-A3B-Instruct Q4_K_M weights on one running llama.cpp server. Clear the slot before each agent starts. Allow prompt caching within a task. Normalize temperature to zero and cap each generation at 4,096 tokens. Each harness supplies its own instructions, tools, context management and API format. All use a fresh home and checkout for every task. Kaos has learning enabled and the test command provided in the prompt configured as its verifier.

Run the [12 original bug fixes](../branch_retention/extended.py) plus [three new tasks](tasks.py) in order. The added tasks cover duplicate ledger events, cart totals after discounts and grouping unsorted timestamps. Rotate which harness runs first so each occupies each position three times. Use one attempt per harness per task. The addition problem named `smoke` checks setup and never contributes to a score. Run serially, with a 240 second timeout per attempt. Stop for infrastructure failures. Never retry a failed solution to improve a score.

- A fix requires a successful exit, a passing project test suite and correct results on all independent examples. The examples stay outside the agent's checkout. Validate the grader against each starting implementation and its reference solution.
- Measure elapsed time from process launch through exit. Include agent startup, model calls, tools, checks and failed attempts. Exclude server startup, checkout creation and external grading.
- Estimate token cost at a common rate of $0.07 per million input tokens and $0.28 per million output tokens, using the [Qwen3 Coder 30B listing](https://openrouter.ai/qwen/qwen3-coder-30b-a3b-instruct) as a reference. Count the entire prompt on each call, including reused prefixes. The model ran locally. This estimate excludes electricity, hardware, subscriptions, discounts and provider fees.
- Divide each harness's total elapsed time and total estimated cost by its number of correct fixes. Also report the percentage of tasks where it produced the fastest or cheapest passing fix. A tie counts for each winner.
- These are small, single-function projects. A single run on one machine gives no estimate of run-to-run variation. This does not measure large-repository performance, frontier model performance, or the cost of using a subscription.

### Harness settings

We used the native Kaos session with its project verifier, Claude Code in bare print mode with edit permissions, Codex CLI in workspace-write mode, OpenCode in pure mode, and OpenHands SDK with terminal and file editor tools. The original run capped OpenHands at 18 iterations and Kaos at 60 model calls. All five had the same 240-second deadline. See [launch options](run.py) and [SDK setup](agent.py). The local server supports the three model APIs but skips Codex namespace and web search tools. Codex used its default metadata for an unrecognized local model. There were no web tasks.

We measured input length before caching and output length from the server timing log. For Claude Code on queue and Codex CLI on ledger, cancellation stopped the stream before the final usage report. We counted only generated tokens confirmed in the released slot, which can omit one in-flight token. The runner paused after the first of these timeouts. We recovered its counts from that log and resumed with the next task. For exact reproduction use the current meter with the original agent commit.

## Reproduce

Use an isolated machine with disposable accounts. The agents and grader execute generated code. Install the Kaos development environment with router support. Install OpenHands SDK and tools 1.66.0 in a separate environment. Put Codex CLI 0.160.0, Claude Code 2.1.337, OpenCode 1.19.6, Python 3, Node.js and llama-server build 11429 on PATH.

Use [these weights](https://huggingface.co/unsloth/Qwen3-Coder-30B-A3B-Instruct-GGUF/blob/b17cb02dd882d5b6ab62fc777ad2995f19668350/Qwen3-Coder-30B-A3B-Instruct-Q4_K_M.gguf). Verify SHA-256 `fadc3e5f8d42bf7e894a785b05082e47daee4df26680389817e2093056f088ad`.

From the repository root, set `MODEL` to the absolute weight file path and `OH_PYTHON` to the OpenHands Python executable.

```sh
export RUN="$(mktemp -d)"
sh benchmarks/matched/server.sh &
server_pid=$!
until curl --silent --fail http://127.0.0.1:19518/health; do sleep 2; done
.venv/bin/python benchmarks/matched/run.py kaos codex claude openhands opencode
.venv/bin/python benchmarks/matched/run.py
kill "$server_pid"
```

Collect a complete run with `.venv/bin/python benchmarks/matched/archive.py --collect`. To verify the published grades without a model server, run `.venv/bin/python benchmarks/matched/archive.py` on an isolated machine. It tests all starting and reference implementations, reconstructs the submitted projects, checks the recorded token sums and reruns the project tests and external checks. Replaying a submission cannot reproduce the timing of the original model calls.

## Follow-up on the same 15 projects

We identified two issues during the first run. The model could repeat an incorrect expectation in a test it wrote itself, or rename a public function to match an import it invented. We added feedback for a repeated failing assertion or a missing import. We also found that the initial OpenHands SDK configuration stopped at 18 iterations on a search task even though the submitted code passed both checks.

For the follow-up, use all 15 tasks, one attempt per harness per task. Give both Kaos and OpenHands SDK up to 60 iterations within the same four-minute timeout. Alternate which goes first, starting with Kaos. Keep the server, hardware, cache policy, prices and grader unchanged. Report these runs separately, including failures. The follow-up reuses development tasks.

The original five-harness run used commit `f7603bd`. The follow-up used [170151b](https://github.com/canivel/kaos/commit/170151b). To reproduce the follow-up on the follow-up revision, use a fresh `RUN` folder with the same model and server setup, then run `.venv/bin/python benchmarks/matched/followup.py`. Add `--collect` to validate and collect the submissions after the run.

### Follow-up results

| Harness | Fixed | Correct code | Regression caught | Time per fix | Est. cost per fix |
| --- | ---: | ---: | ---: | ---: | ---: |
| Kaos | 73.3% | 93.3% | 73.3% | 87.0 s | 2.17¢ |
| OpenHands SDK | 86.7% | 86.7% | 20% | 58.9 s | 1.23¢ |

[All 30 submissions](followup.json)

OpenHands completed more tasks in this retest. Kaos passed both code checks on the parking, shopping cart and timestamp tasks but did not finish. In the first run, the booking task exposed an unintended rename. Kaos preserved the original function name and passed that task in the follow-up. These runs informed the final changes to the desktop build.
