# Matched Data Science builds

Compare identical Factory jobs under three configurations. General has plain assignments. The frozen comparator uses a role name and an enforced file contract (science/0). The candidate adds role procedures (science/1). These are development variants. None is a previously shipped specialist.

The primary outcome is the share of builds reaching review with all expected outputs and passing the independent acceptance command. The proposed promotion threshold is a gain of at least five percentage points over General with a paired family bootstrap 95% lower bound above zero. Also report the frozen comparison, failures, total measured tokens per verified delivery, wall time, and the share of families passing all variants. No dollar estimate for local inference. Neither rejected runs nor timeouts are dropped.

The matrix contains 12 Python task families, three API and input variants per family, and all three configurations per variant. Four repairs use a single worker, four integrations and four small new components use two sequential workers with separate files. These are bounded coding assignments, not full product builds. General receives the same decomposition and dependencies to isolate the effect of the specialist contract. Seeds vary the API and acceptance inputs, not sampling temperature. The single model runs locally at temperature zero. Randomize arm order within each matched variant. Use a fresh root and database, no saved lessons, no retries or paid fallback. The shared per-build limits are 18 calls, 65,000 tokens and a 240-second timeout. Wall time includes contention between simultaneous trials. Before inference every control must reject the unfixed fixture and accept the reference. No acceptance commands in the worker prompt.

Pilot on Qwen3.5 4B used a separate variant of the as-of repair. Main run uses Qwen3.8 27B with three fresh variants per family. Never tune on these results and then call this set fresh.

## Reproduce

Use a disposable checkout with the Kaos router and desktop development dependencies, a supported offline sandbox, Git and Python 3.11+. Start an OpenAI-compatible loopback model server on port 19975. The server must expose the chosen model as `default_model`. Record and check its actual revision before starting. The model argument labels the run and does not configure the server. For the original run we disabled thinking, set temperature to zero and capped a response at 900 tokens. Four concurrent builds shared one Apple silicon Mac.

```sh
export PYTHONPATH="$PWD"
python benchmarks/factory/science/run.py /tmp/fresh-matrix --parallel 4 --port 19975 --model MODEL_AND_REVISION
python benchmarks/factory/science/report.py /tmp/fresh-matrix/rows.jsonl
python benchmarks/factory/science/replay.py /tmp/fresh-matrix
```

The runner requires a new directory. Keep its databases, patches and local paths private. Replaying a patch rechecks output ownership, digests and acceptance under the current code. It does not repeat inference. The summary rejects missing or duplicate trials, mixed models, unequal contract hashes and inconsistent success records. A model error is an unsuccessful attempt with incomplete usage. Retain the measured tokens and avoid claiming exact hardware cost. A confidence interval uses 20,000 paired resamples of the 12 families. The three variants within a family stay together.

## Evaluate the forecast workflow separately

Run `PYTHONPATH=. python benchmarks/factory/science/projects.py` for [30 synthetic project checks](projects.json). The random seeds select the year, scale and readings. Each test writes a new hourly project, checks automatic selection and a manual override, and changes all holdout readings to check that training and model selection stay unchanged. The 12 variable and missing-reading cases reached review. The 18 controls correctly blocked serving for equal error, inadequate coverage or higher evening error. These tests validate the workflow without measuring coding agents or real utility data.

## Verified file drafts

The follow-up separates three questions. The diagnostic run repeats four troublesome variants under the original three configurations. The regression run tries `science/2` on the original 36 variants and compares it with the archived measurements. The new comparison pairs General with `science/2` on 12 different contracts. We count all model calls and reported tokens, including failed attempts, and require the original independent delivery checks. A new procedure needs evidence beyond a reduction in calls before becoming the default.

Use the same server revision and settings as above. Each directory must be new.

```sh
python benchmarks/factory/science/run.py /tmp/diagnosis --matrix diagnosis --port 19975 --model MODEL_AND_REVISION
python benchmarks/factory/science/run.py /tmp/regression --matrix regression --port 19975 --model MODEL_AND_REVISION
python benchmarks/factory/science/run.py /tmp/fresh --matrix fresh --parallel 2 --port 19975 --model MODEL_AND_REVISION
python benchmarks/factory/science/replay.py /tmp/fresh
python benchmarks/factory/science/turns.py
```

The last command recounts the committed rows. Each trace contains the worker number, tool name, a per-build identifier for identical inputs and the observed status. The identifier has no meaning across builds. The status uses tool errors and visible shell exit markers. A zero exit code for a diagnostic says nothing about final acceptance. Direct proposals have no model tool calls. Their isolated test and the combined tests still run. The runner keeps the tests independent by placing the acceptance command outside the worker prompt. The main verification in this matrix checks Python syntax. The separate forecast service uses behavioral tests for each available component.

We ran the three queues on the same Mac, sometimes alongside other validation. Do not compare wall times. The fresh run used two slots. One fixture initially encoded its exception test as a multiline command. Factory stopped the runner before that fixture started. We kept the four completed pairs, encoded the same assertion on one line, and restarted at offset 8 including both sides of the interrupted pair. The first specialist attempt on that pair passed. The General side did not yield a verdict before cancellation. The interrupted pair is excluded from the comparison. No model changes were made between those attempts. New tasks become regression fixtures after this run.
