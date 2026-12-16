# Project workflows and specialist agents before Kaos 4.0

[Release roadmap](releases-39-41.md) · [Factory design](software-factory.md) · [Current learning behavior](../learning-310.md)

**Kaos 3.12.** [Try local forecasting](../factory-demand.md). It uses fixed statistical procedures. The [Data Science team](../factory-specialists.md) can also write and verify a forecasting service. Role definitions ship inside Kaos and use its existing release signature. Independently signed module upgrades and full product comparisons remain open. The existing product examples test what Factory can build. This proposal makes their delivery requirements reusable on a new project. The first workflow is Data Science. [Kaos 3.12.1](../factory-patterns.md) adds the picker, local suggestions and editable patterns from generated plans. Kaos 3.13 adds [editable steps and project pins](../factory-modules.md). Calibrated confidence remains open.

[Agent evolution](../factory-specialists.md#evaluate-each-change) now supports automatic selection, evaluation, project evidence, freezing and repeatable check promotion. [Local levels and feedback](../factory-levels.md) are available in 3.14. The [evaluation runner](../../benchmarks/factory/evolution) separates offline controls from model trials. Cross-module ranking and full product trials remain open. Kaos 3.12 includes opt-in verified drafts and a local pool for approved team structures. Teams come from builds that passed their checks. Reuse requires new project inputs and approval. The pool does not change model weights, rank agents or sync to other devices.

## Release order

| Target | What a user can do | Evidence required to ship |
| --- | --- | --- |
| 3.12 | Start a Data Science project from a brief, inspect the proposed workflow, replace it or use General. | Versioned plans, independent evaluation, correct routing and an end-to-end forecast from a clean checkout. |
| 3.13 | Use SaaS, iOS and Android development, Three.js game development or AI research. Combine modules for one product. | Each module passes its own lifecycle tests, negative controls and comparison against General on unfamiliar projects. |
| 3.14 | Choose whether each specialist evolves. Inspect levels, replay evidence, freeze a version or undo a change. | Automated comparisons, opt-out, human feedback, promotion, demotion, retirement and recovery work in all five modules. |
| 4.0 | Share approved, versioned specialists with team runners. | 3.14 complete. Verify team isolation, budgets, independent approvals and audit history. A personal setting never enrolls the team. |

Implementation can start alongside 3.11 remote review. Developing a mobile app inside Factory is separate from the Kaos phone clients planned for 4.1.

## Design constraint for every module

Treat workflows as starting points. Keep sample filenames, schemas, units and test fixtures in the examples. A project can use a different stack, change the stage order, supply its own acceptance criteria, import individual steps, pin a reviewed revision or bypass the workflow. Check each new feature on an unrelated project with unfamiliar file names. A suggested role grants no permissions. Keep executable gates separate from review notes.

## The first user experience

> Forecast hourly electricity demand a day ahead. Use the last two years of readings. Give our operations team an API and tell us when to retrain.

1. **New build → Workflow → Auto.** Show “Data Science · forecasting” with the reasons, for example the requested forecast horizon and a timestamped dataset schema. Inspect local filenames and permitted metadata first. Do not upload the dataset for classification.
2. Show the target, decision time, expected output, allowed compute, time limit, validation strategy and unanswered questions. Ask when readings become available. The answer changes which observations the model may use.
3. Show the proposed stages, owners, specialist versions, models, tests, required devices, expected cost range and stop conditions together. The user can change any stage before approval. Record a hash of the approved plan.
4. Run independent work concurrently within Factory's worker limit. Show each stage's actual output, pass or failure, spend and next decision. A failed gate sends the specific evidence to the responsible worker. The retry consumes the same budget.
5. Deliver the best verified result with a reproducible run, limitations and rollback instructions. A baseline that beats the new model stays in use. A valid negative result can complete the research request while blocking a model release.
6. Show what could be learned. Each proposal includes the failure, a corrected run and a valid example it must leave alone. The project owner controls adoption.

**Selection policy.** Explicit selection wins. A reviewed project pin wins over inference. Auto preselects one workflow only when intent and project evidence agree or the user explicitly describes one unambiguous product in an empty folder. Conflicting evidence shows choices. Otherwise use General. A notebook in a web repo is insufficient. For “sell predictions in a dashboard”, compose Data Science and SaaS around one versioned prediction API, deduplicate stages and use one budget. Stop on conflicting ownership or incompatible gates. Selection never grants execution permission.

## Data Science from research to operation

Use the demand forecast as a teaching project. Reserve other datasets, time windows, units, missingness patterns and prediction horizons for independent evaluation.

| Stage and specialist | Deliverable | Independent evaluator |
| --- | --- | --- |
| Research lead | Decision, forecast origin, horizon, target units, source references, permitted data use and success criterion | Require an owner-approved objective, metric and publication boundary before training. |
| Data engineer | Immutable input manifest, schema, availability timestamps, hashes and split IDs | Detect duplicate entities across forbidden splits, wrong units, future features and unapproved fields. Construct the sealed test period before exploration. |
| Analyst | Train-only exploratory report on gaps, outliers, seasonality, missing periods and subgroups | Recompute summaries and confirm that every fitted transformation sees training data only. Include daylight saving transitions. |
| Baseline specialist | Seasonal naive and simple statistical forecasts, rolling validation windows and loss by horizon | Recompute the previous-week prediction from data available at the forecast origin. Verify the same rows, units and metric across competitors. |
| Model developer | Seeded training pipeline, locked dependencies, experiment ledger and candidate artifact | Rebuild from scratch within a declared compute budget. Verify training and inference feature parity and selection on validation data only. |
| Independent evaluator | One sealed comparison, uncertainty, slice errors and failure report | Compare held-out mean absolute error with the baseline and the predeclared tolerance for peak hours. Reject a candidate that improves the average by sacrificing a required slice. |
| Serving engineer | Versioned API, input schema, serialized pipeline, load report and previous artifact | Compare batch and API output within declared tolerance. Exercise missing and late data, restart, latency and rollback. |
| Operations reviewer | Model card, ownership, alert thresholds and retraining proposal | Replay drift and delayed labels. Verify alert delivery in a test sink. A retraining trigger cannot deploy a replacement. |

**A deterministic lesson.** A reading timestamped 09:00 reached the service at 09:20. The 09:05 forecast used it. After fixing the join, replay an input received at 09:20 and assert that it cannot change the 09:05 prediction. A reading received at 09:04 must remain eligible. Run both checks on the feature pipeline and the serving path. Scope the lesson to that feature contract. A string search for a column name cannot establish point-in-time correctness.

## Four more modules

| Module | Specialists and lifecycle | Example hidden test and counterexample |
| --- | --- | --- |
| SaaS | Product owner defines tenant and billing contracts. Data and API workers implement migrations and idempotency. UI worker completes the customer journey. Release reviewer checks observability, staging and rollback. | Deliver one usage event twice. Charge once, keep a different event and verify the ledger for two tenants independently. Restore the previous schema on a disposable copy. |
| Mobile | UX and accessibility lead defines states. iOS and Android workers implement local persistence and sync. Device reviewer tests upgrade, recovery, battery and signed distribution. | Save a note offline, kill the process, upgrade and reconnect twice. Require one original note and one intentional edit. Separate simulator, emulator and physical-device evidence. |
| Three.js game | Designer defines the playable objective. Gameplay, camera, world and rendering workers implement a small playable scene. QA records a seeded input replay, performance trace and structured playtest. | Resume a checkpoint after a camera transition. Verify reachable objectives, collisions, one reward per objective, a legitimate second reward and frame-time percentiles on named hardware. A screenshot alone cannot verify playability. |
| AI research | Researcher records sources, hypothesis and compute limit. Reproduction worker rebuilds a baseline. Experimenter runs the proposed change and ablations. Independent reviewer reruns the result and audits the report. | Recompute tables from logged seeds. Remove the proposed component and check that the report describes the measured difference. Unsupported claims fail. A reproducible null result is valid. |

Add other domains after the first five validate. Candidates include data engineering, service migrations and infrastructure delivery. A new module needs a maintainer, reproducible fixtures, independent evaluators, documented limitations and a retirement policy.

## How Factory runs a module

- Store a versioned declarative manifest with module ID, compatible engine versions, matching evidence, artifact schemas, stage dependencies, role IDs, approved tools, evaluation IDs, budgets and stop conditions. Start with signed built-ins. Repository files can request a module. They cannot supply trusted evaluators or grant permissions.
- Compile the manifest into existing Factory assignments and verification steps. Run in waves of up to four workers with explicit input artifacts and separate workspaces. Validate the dependency graph, stage ownership, required tools and cost ceilings before starting. Persist completed stage hashes so a resumed build rechecks changed inputs and all dependent stages.
- Record a specialist as a role, versioned procedure, model and configuration, allowed tool set, scoped check versions and evaluator suite. A role can use a local or hosted model. Switching model or evaluator versions requires fresh evidence. Keep role history and model-specific performance visible separately.
- Keep raw data, code, private feedback and hidden evaluation inputs local by default. Export a redacted manifest and signed result summary only on user request. Apply, merge, publication, device access and external spend keep their own approvals.

## User controls for recursive self-improvement

**Settings → Factory → Evolve specialists** defaults to **Off**. A project can restrict a global choice. Each role can be frozen independently. This control is separate from ordinary project checks and their existing approval rules.

| Mode | Background activity | Can the active specialist change? |
| --- | --- | --- |
| Off | No evolution jobs, new learning records for role evolution or background model calls. Normal project verification continues. | No. Keep the pinned version. |
| Evaluate | Run approved comparisons within a limit. Show evidence and proposals. | No. |
| Review | Also create candidate versions and notify the owner with the comparison. | Only after explicit approval. |
| Automatic | Evaluate approved categories of reversible changes, then try a passing candidate on a limited share of eligible local runs. | Yes within policy. New tools, expanded permissions, shared rules and external actions require separate approval. |

Show daily calls, tokens, cost, device time and remaining budget. Unknown pricing requires an explicit call or time budget. Never borrow a build's remaining allowance. Turning evolution off cancels pending and active optimization jobs, invalidates pending promotions and prevents new charges from being initiated. Keep an audit record of already incurred work. Offer export, deletion and restore. Test a restart during each transition.

1. **Observe.** Record a verified failure and correction with scope, stage, artifact hashes and outcome. Separate user preference from functional failure.
2. **Propose.** After independent recurrence, propose one narrow change to an executable check, procedure or routing decision. Reproduce the defect on the old version and pass the correction twice. Include clean near misses. Reject flaky or overbroad checks.
3. **Evaluate.** Compare the current specialist and candidate on separate hidden tasks. A worker cannot see expected answers, rewrite the tests, grade itself or tune on the final holdout. Preserve all failed attempts and costs.
4. **Decide.** Keep, revise or archive the candidate. Require each existing check's activation policy as well as the evolution setting. Log the evidence, reviewer, policy and prior version.
5. **Monitor.** Start with a small approved trial, compare results with the last known good version and restore it on a critical regression. A verified false alarm suspends the offending check for review. Track benefit, harm, frequency and runtime. Retire stale or harmful checks through the existing evaluation and restoration process.

## Automated benchmark protocol

Use three arms on the same fresh task, repository snapshot, model revision, tools, sandbox, time and token limits. Compare General Factory, the frozen specialist and its proposed successor. For a routing change, hold the available model pool and total budget constant and report the actual choices. Keep model comparisons separate.

- **Before every change** run schema checks, positive and negative fixtures, a deliberately broken implementation and a known-good reference. A grader that accepts the broken control is invalid. A missing device, unavailable model or corrupt dataset means incomplete. It cannot count as a pass.
- **After an approved delivery** verify the artifact independently, attribute results to the responsible role and deduplicate by task family and revision. Keep failures, cancellations, retries, timeouts and missing measurements visible. Distinguish an external outage from a functional failure.
- **On a budgeted schedule** replay development cases in isolation. Use fresh sealed cases only for a promotion decision. Rotate exposed cases into regression tests. Separate authoring, evaluation and promotion identities.
- **For each release** start with 12 independent task families per module, split evenly between fixes, multi-component changes and new products. Run three seeds in each arm. The initial five-module matrix is 540 runs. Add new families if evidence is inconclusive. This is a proposed workload, with no claim that these runs have happened.
- **Report** first-pass completion, verified completion within budget, all-three-seeds reliability, regressions caught, false alarms on clean controls, human acceptance, latency, total tokens and cost per verified delivery including failed attempts. Show denominators and paired 95% confidence intervals resampled by task family. Report unknown costs separately. Compare modules individually.
- **Promotion rule** predeclare one primary objective, a meaningful improvement and guardrails before opening a holdout. Start with a five percentage point completion gain and a paired lower confidence bound above zero. For efficiency-only trials require at least 10% lower cost per verified delivery with completion no more than two points worse at the lower bound. Never allow an unresolved critical failure, an invalid grader or a regression on a required clean control. Inconclusive results keep the incumbent. Require a fresh confirmation set for repeated selection.

## Levels, human feedback and reversibility

Show a small level badge beside each specialist in the Agents tab. Open it to see the last delivery, most useful check, false alarms, evaluator breakdown, score history, missing evidence and a **Freeze** or **Restore** action. Allow hiding badges. A level changes neither permissions nor spend.

Proposed initial score per module, role, model configuration and evaluator version, using percentages on a 0–100 scale:

| Signal | Weight | Measurement |
| --- | ---: | --- |
| Independent task completion | 40% | Verified first-attempt outcomes on distinct comparable tasks |
| Reliability | 20% | Families passing all three controlled repeats |
| Regression control | 20% | Mean of defect detection and clean-control pass rates |
| Efficiency | 10% | Verified tasks meeting both declared time and usage budgets |
| Human preference | 10% | Confirmed acceptance or blind comparison against the prior version, with one vote per reviewer per task and a neutral prior |

Use the last 50 eligible task families, balanced by difficulty. Require all four objective signals. With no feedback, show it as missing and use a neutral 50 for its contribution. For feedback use 100 × (positive + 2) / (rated + 4). Show the raw counts. A user can reject a result, choose a reason or withdraw feedback. Route reports of incorrect behavior to a reproducible case. Do not treat a preference as a failing test. This is human feedback for selection. Any future reinforcement learning from human feedback that updates model weights needs separate consent, data governance and an independent trial.

| Level | Minimum distinct verified deliveries | Minimum score |
| --- | ---: | ---: |
| 0 · Evaluating | 0 | Pending |
| 1 | 5 | 65 |
| 2 | 12 | 75 |
| 3 | 25 | 85 |
| 4 | 40 | 92 |
| 5 | 50 | 96 |

Require two consecutive qualified evaluation windows with fresh evidence for a level change. Count only one delivery for a repeated task. Never award points for messages, tokens, check volume or repeated easy runs. Drop one level if two consecutive windows fall more than three points below the current threshold. Immediately suspend automatic selection for a confirmed critical failure and restore the last verified version. Show expired evidence as stale. Requalify after a material evaluator or model change.

**Example.** A forecasting specialist with 26 deliveries scores 90 for completion, 85 for reliability, 95 for regression control, 80 for efficiency and 70 for preference. Its score is 87. After a second qualifying evaluation it reaches level 3. Two later windows at 81 and 80 move it to level 2. The activity log should show which checks failed and why the level changed. Calibrate these proposed thresholds against historical decisions and simulated feedback abuse before enabling them.

## Interfaces and definition of done

Proposed CLI commands include `kaos factory modules`, `kaos factory plan --module auto`, `kaos factory evaluate` and `kaos factory specialists history`. Add read-only MCP inspection for module plans, comparison evidence and specialist history. Keep changes to consent, budgets, adoption and rollback behind local approval. Provide matching desktop actions, JSON schemas, help, migration tests and a compatibility path for 3.10 plans.

For every module, ship a sample repository, a written tutorial, a narrated YouTube walkthrough, one failed example, a corrected version and a reproducible evaluation report. Update the website, README and feature list. Keep hidden benchmark families separate from public tutorials.

## Design references

- [MLE-bench](https://openai.com/index/mle-bench/) informs the separation of ML task performance and resource use. [Scikit-learn's leakage guidance](https://scikit-learn.org/stable/common_pitfalls.html) informs the split and transformation checks.
- [PaperBench](https://openai.com/index/paperbench/) motivates grading research subtasks and independently evaluating the grader. [Anthropic's agent evaluation guide](https://www.anthropic.com/research/demystifying-evals-for-ai-agents) discusses multiple trials and verifying actual results.
- [Android offline-first design](https://developer.android.com/topic/architecture/data-layer/offline-first) and [Playwright traces](https://playwright.dev/docs/trace-viewer) inform the recovery and browser evidence. [OpenAI's human feedback research](https://openai.com/index/learning-to-summarize-with-human-feedback/) describes a separate training process.

The releases, weights, budgets and thresholds above are Kaos design proposals. None of the cited benchmarks has certified a Kaos specialist.
