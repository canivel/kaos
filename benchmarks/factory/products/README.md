# Matched product tasks

This development benchmark measures implementation from a supplied contract. It does not measure workflow discovery, equivalent planning quality, long-term learning, or the ability to ship a full product. Each category has two tasks. A single task changes the overall success rate by ten percentage points.

| Area | Task one | Task two |
| --- | --- | --- |
| SaaS | Isolate tenant usage, handle retries and display cost units correctly in a browser | Migrate, restore and reconcile seats |
| Mobile app logic | Queue offline edits and process versioned acknowledgments | Restore navigation after a persisted data upgrade |
| Game logic | Collect rewards once in 3D and resume a checkpoint | Replay fixed steps with variable frame times |
| AI research | Match paired seeds and accept null results | Audit a claimed ablation effect |
| Data Science | Respect observation and arrival times when serving predictions | Reject a candidate that harms a required subgroup |

The mobile and game tasks use JavaScript modules. The other tasks use the Python standard library. These are small integration contracts. They do not exercise a physical device, rendering performance or a real training run.

## What stays fixed

Use an isolated Mac without credentials or private files. The runner executes generated code. Use the [matched runner prerequisites](../../matched/README.md), a separate OpenHands Python environment in `OH_PYTHON`, OpenCode on PATH, Chrome and playwright-core on NODE_PATH. Run from the repository root. Use one local model server, one slot, the same model weights, a fresh checkout and a fresh home per attempt.

```sh
export PYTHONPATH="$PWD"
export RUN="$(mktemp -d)"
MODEL=/absolute/path/to/model.gguf sh benchmarks/matched/server.sh &
# Wait until http://127.0.0.1:19518/health returns OK.
python benchmarks/factory/products/compare.py "$RUN/trials" costs seats offline upgrade checkpoint replay paired ablation late slices
python benchmarks/factory/products/report.py "$RUN/trials"
```

Each arm receives the same user request, interface descriptions in README.md, starting files, smoke test and visible acceptance test. General and specialist Factory use the same predetermined assignment per file and dependency order. This isolates the file drafting procedure and excludes planning time. OpenCode and the OpenHands SDK choose their own breakdown. This is an asymmetry when comparing across products.

The gateway fixes sampling, caps each response at 4,096 tokens and allows 24 inference requests in 300 seconds. One harness runs at a time. The runner shuffles the order once with seed 313 and rotates it per task, clearing the model slot between runs.

## How to read the report

A pass requires a clean exit, exactly the allowed changes, a passing syntax check, acceptance test and hidden checks. The cost dashboard also has to pass a Chrome journey and a stored-row check. An incomplete Factory run cannot submit its provisional patch. A timeout counts as a failed attempt even if partial work is visible on disk. A failed scope check prevents later checks from running. The hidden inputs are outside the generated project, but are public in this source tree after publication.

Time includes process startup and harness verification. It excludes external grading. Seconds and tokens per success include the cost of failed attempts. Prompt tokens include cached context. If any meter is incomplete the report omits token comparisons. Local inference has no measured API bill. Do not translate token counts into dollar savings.

Keep new trials in a new folder. The runner skips completed attempts when resuming an interrupted batch. Do not mix versions or replace a product failure with a retry.
