# Build a demand forecasting service with four agents

**3.12 development preview.** Use this guide when you want Factory to write Python code. If you want to evaluate a model on real electricity readings without using a coding agent, [run the local forecast](factory-demand.md).

[Watch the 68-second run](../media/specialists.mp4) · [Captions](../media/specialists.vtt)

## Define the delivery rule

At midnight we predict the next 24 hours of electricity demand. The current service repeats last week’s reading for each hour. We want to replace it with the median of the past seven readings for that hour. Two conditions have to hold. The average absolute error must fall and the evening error must stay the same or fall. A reading delivered after the forecast deadline must never affect a prediction.

Copy [the starter](../examples/demand-team) to an empty project folder. It contains an interface description, a component test and a separate acceptance test. Run the acceptance test before you start. It fails because the four Python modules are missing.

## Review the assignments

In a source checkout with the desktop dependencies installed, run `PYTHONPATH=. python scripts/forecast_preview.py --team`. This creates a local starter in `~/.kaos-checks-preview/DemandTeam`. You can also choose **Software Factory → New build → Data Science team** with your own folder. The draft uses the example interfaces. Adjust the tasks, filenames, dependencies and tests to fit your project.

![Four roles and the order in which they start](../website/assets/factory/team-plan.webp)

| Worker | Required output | What happens |
| --- | --- | --- |
| 1. Data engineer | `features.py` | Reject future and late readings. Keep legitimate zeros. |
| 2. Model developer | `model.py` | Use the approved rows to compute last week’s estimate and the seven-day median. |
| 3. Evaluation engineer | `evaluate.py` | Compare both methods on complete pairs. Require evidence for the evening hours. |
| 4. Serving engineer | `serve.py` | Use the decision and predictions to return the selected values in request order. |

The model and evaluation workers can start together after the data worker finishes. The serving worker receives all three patches. Click a role to edit the task. If you change a required output, update the file named in the task too. **Use General** keeps the assignments and removes specialist procedures and output contracts.

![Qwen running the model and evaluation assignments in separate worker copies](../website/assets/factory/team-parallel.webp)

## Run and verify the change

1. Choose a configured model for each assignment. Each worker has up to 30 steps. Check the shared budget before approving. Hosted providers can receive project context and charge for calls. The draft makes no model calls.
2. Review **Verification plan**. For the starter, check that the two commands run the correct Python environment. The first checks every available component. The starter includes tests for delayed readings, missing values, evening error and rollback. The final test checks the four modules together. The acceptance script is visible in this teaching project.
3. Choose **Check assignments**. After reviewing the commands and project, approve work in temporary copies and start. Watch the worker states. A missing file or an extra edited file fails that assignment. Downstream workers need all their inputs.
4. Open the final acceptance output. A test reading of 400 kW arrives one hour late. It must be excluded. The baseline is 9 kW and the median is 5 kW. When the candidate improves the overall score but increases evening error, the service must return 9 kW.
5. Review the diff and the output digests. Kaos checks each worker’s file contents on the combined patch. Recheck if unrelated project files changed. Applying writes the reviewed changes to the local folder. It never deploys the service.

Learning follows your existing Factory setting. Active checks still run. This workflow uses built-in, versioned role procedures. It does not promote agents or change their procedures automatically.

## Let Kaos gather files and run the check

[Watch the one-minute tutorial on verified drafts and the agent pool](../media/project-agents.mp4) · [Captions](../media/project-agents.vtt)

Choose **Try verified drafts** before approving the team. This selects the experimental `science/2` procedure. General and earlier saved plans keep their current behavior.

For one small source file, Kaos collects its current contents and the outputs of the workers it depends on. If the assignment says “Read README.md”, Kaos includes that file too. The model gets the goal, assignment, applicable project instructions and those inputs. Kaos asks for one complete file. The model can defer to tools if it needs more context.

Kaos checks the proposed file in a disposable copy with your verification command. After a failure, the model gets one chance to repair it there. If the proposal is incomplete or still fails, the regular tools can use the remaining budget. A permission denial stops the attempt. The final acceptance test still runs on the combined code. Choose a verification command that works while later files are missing. Reserve tests that require the whole service for final acceptance.

This path supports Python, JavaScript, TypeScript, Rust, Go, Java, Kotlin, Swift and Ruby source files. Each input must fit in 6,000 bytes and the combined input in 10,000 characters. Multi-file assignments, configured tool hooks and larger inputs use the usual tool loop. The [measured tasks](../benchmarks/factory/science/README.md) cover Python.

## Reuse the agents on another project

1. Choose **Suggest plan**. When each assignment names one supported file, choose **Create file agents**. For a manual plan, open **Project agents and local pool**. For custom roles, begin each assignment with an explicit target such as `Edit only src/clean.ts. Drop duplicates by event ID.` Select prerequisites and choose **Create agents from assignments**. Kaos derives one agent per file locally, without a planning call.
2. After all gates pass, the team appears in that folder’s history. **Load assignments** restores the file names, tasks and dependencies. Review the current models and test commands before you start.
3. Select **Add to pool** to share the team on this device. Other projects see only roles, file types, procedure versions and dependencies. The pool excludes source code, prompts, paths, models, commands, learned checks and approvals.
4. In another project, write new assignments with matching file types in the same order. Select **Use team**. Check the dependency order, choose the models and review the destination’s tests. Starting the build requires fresh approval.
5. **Withdraw** removes that build’s contribution to the pool. Another shared build with an identical structure can still supply the template. Existing drafts and builds keep their assignments.

## Use the CLI or MCP

Run these commands from the source checkout with the preview installed. Replace `MODEL` with a configured name from `kaos models ls`. Keep the plan outside the project. Inspect it before using the approval flag.

```sh
cp -R examples/demand-team /tmp/my-demand-project
kaos factory specialists "Forecast hourly demand with an evening error limit" \
  --cwd /tmp/my-demand-project --model MODEL \
  --verify "python3 -B smoke.py" --acceptance "python3 -B acceptance.py" > team-plan.json
kaos factory preflight team-plan.json
kaos factory run team-plan.json --approve
```

For an MCP preview, call `harness_factory_workflow` with `{"goal":"Forecast hourly electricity demand","specialists":true}`. The response contains a draft with placeholder model names. For a completed build, use `harness_factory_show` with the project’s `cwd` and `run_id` to see the roles, procedure versions, output counts and digests. These tools cannot approve work.

Add `--direct` to `kaos factory specialists` or set `"direct":true` alongside `"specialists":true` for verified drafts. For a read-only list of portable teams, pass `{"goal":"Inspect teams","agent_pool":true}` to `harness_factory_workflow`.

```sh
kaos factory agents --cwd /tmp/my-demand-project
kaos factory agents --cwd /tmp/my-demand-project --share BUILD_ID
kaos factory agents --cwd ./another-project --draft next.json --team TEAM_ID > bound.json
kaos factory agents --cwd /tmp/my-demand-project --withdraw BUILD_ID
```

Use the destination project’s own plan for `next.json`. Omit `--team` to generate file agents directly from its assignments. Review `bound.json` before starting any work.

## What changed in testing

On 12 new Python tasks with the same local Qwen3.8 27B model, verified drafts passed all 12 using 31 calls. General passed 11 using 85 calls. The four-agent forecast example took one model call per file and passed 1,000 additional synthetic cases. These are small tasks on one model. [Read the results and limitations](../benchmarks/factory/science/README.md).

In [108 matched builds](../benchmarks/factory/science/README.md), General and role-only workers each completed 88.9% of tasks. Workers with full procedures completed 75.0%. General remains the default. The team draft uses the role and file contract (`science/0`). To try the longer procedure in a separate experiment, change the `procedure` values in the draft JSON to `science/1` and review the plan again.
