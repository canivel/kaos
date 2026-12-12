# Do corrections transfer to the next file?

[Registration](registration.md) · [Runner](run.py) · [Every trial and solution](results.json) · [Previous harness comparisons](../terminal_bench/dev/README.md)

On December 12, 2026 we tested four ways of giving a coding agent a project convention. **The checks caught two violations. Neither repair passed the behavior test.** The written instructions did better in this run.

| Fresh task | KAOS checks | KAOS lesson | KAOS plain | Codex + AGENTS.md |
| --- | :---: | :---: | :---: | :---: |
| Exclude disabled recipients | Fail | Pass | Fail | Pass |
| Set a request timeout | Pass | Fail | Pass | Pass |
| Round half cents up | Fail | Pass | Fail | Pass |
| Clean control | Pass | Pass | Pass | Pass |
| **Independent tests passed** | **2 / 4** | **3 / 4** | **2 / 4** | **4 / 4** |
| Total reported tokens | 64,468 | 46,119 | 45,842 | 258,742 |
| Tokens per pass, failures included | 32,234 | 15,373 | 22,921 | 64,685.5 |

### Why detection and repair differ

* **Recipients.** The check detected the old call. The agent switched to the recommended helper but passed every recipient as enabled. The call check passed and the hidden behavior test failed. This is why a check for a prohibited API cannot certify the data returned by the replacement.
* **Rounding.** The agent left the prohibited call in place. KAOS reported a failed check after the repair attempt. The grader also failed the solution.
* **Timeout.** The checks arm and plain KAOS used a timeout on the first attempt. KAOS with a written lesson did not produce the target file.
* **Control.** All four implementations passed. The active rule did not request an unnecessary repair.

### What this measures

Each arm started with the same corrected example and a separate legacy helper. The runner supplied the before and after files directly to the compiler. It did not pay for a training conversation. Each trial got one fresh task. KAOS ran its native tools with GPT-6.1 Terra via Codex CLI. Codex ran the same model with its own tools and the correction in AGENTS.md. Both used the same local login. Token totals include reported input and output. The harnesses handle context, caching and tool calls differently. These totals do not measure price.

We fixed the [plan and fixtures](https://github.com/canivel/kaos/commit/837a233) before the run. The check implementation used in the comparison is in [19b6a5d](https://github.com/canivel/kaos/commit/19b6a5d). Later changes add activity history, manual checks, validation and file path handling. We did not retune the tasks or repeat unsuccessful trials. The customer directory walkthrough is a separate demonstration.

There is one observation per condition per task. The fixtures are small, hand-written Python projects. These results do not establish a general ranking, a savings rate or an improvement over written memory. The earlier Terminal-Bench comparison ran a different agent with learning off.

### Reproduce

Use a Mac with the sandbox available or a Linux environment with working bubblewrap. Install the repository's router dependencies and sign in to Codex. The runner uses your quota for 16 live trials. Each trial gets its own temporary checkout. The destination directory must be new.

```sh
PYTHONPATH=. python benchmarks/project_checks/run.py /tmp/kaos-transfer
```
