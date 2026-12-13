# Fifteen bug fixes on one local model

## Protocol

Compare Kaos, Codex CLI, Claude Code, OpenHands SDK and OpenCode on one Apple M5 Max. Use the same Qwen3-Coder-30B-A3B-Instruct Q4_K_M weights on one running llama.cpp server. Clear the slot before each agent starts. Allow prompt caching within a task. Normalize temperature to zero and cap each generation at 4,096 tokens. Each harness supplies its own instructions, tools, context management and API format. All use a fresh home and checkout for every task. Kaos has learning enabled and the test command provided in the prompt configured as its verifier.

Run the [12 original bug fixes](../branch_retention/extended.py) plus [three new tasks](tasks.py) in order. The added tasks cover duplicate ledger events, cart totals after discounts and grouping unsorted timestamps. Rotate which harness runs first so each occupies each position three times. Use one attempt per harness per task. The addition problem named `smoke` checks setup and never contributes to a score. Run serially, with a 240 second timeout per attempt. Stop for infrastructure failures. Never retry a failed solution to improve a score.

- A fix requires a successful exit, a passing project test suite and correct results on all independent examples. The examples stay outside the agent's checkout. Validate the grader against each starting implementation and its reference solution.
- Measure elapsed time from process launch through exit. Include agent startup, model calls, tools, checks and failed attempts. Exclude server startup, checkout creation and external grading.
- Estimate token cost at a common rate of $0.07 per million input tokens and $0.28 per million output tokens, using the [Qwen3 Coder 30B listing](https://openrouter.ai/qwen/qwen3-coder-30b-a3b-instruct) as a reference. Count the entire prompt on each call, including reused prefixes. The model ran locally. This estimate excludes electricity, hardware, subscriptions, discounts and provider fees.
- Divide each harness's total elapsed time and total estimated cost by its number of correct fixes. Also report the percentage of tasks where it produced the fastest or cheapest passing fix. A tie counts for each winner.
- These are small, single-function projects. A single run on one machine gives no estimate of run-to-run variation. This does not measure large-repository performance, frontier model performance, or the cost of using a subscription.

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

The original five-harness run uses commit `f7603bd`. To reproduce the follow-up on this revision, use a fresh `RUN` folder with the same model and server setup, then run `.venv/bin/python benchmarks/matched/followup.py`. Add `--collect` to validate and collect the submissions after the run.
