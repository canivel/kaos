# Build a demand forecasting service with four agents

**3.12 development preview.** Use this guide when you want Factory to write Python code. If you want to evaluate a model on real electricity readings without using a coding agent, [run the local forecast](factory-demand.md).

## Define the delivery rule

At midnight we predict the next 24 hours of electricity demand. The current service repeats last week’s reading for each hour. We want to replace it with the median of the past seven readings for that hour. Two conditions have to hold. The average absolute error must fall and the evening error must stay the same or fall. A reading delivered after the forecast deadline must never affect a prediction.

Copy [the starter](../examples/demand-team) to an empty project folder. It contains an interface description, a syntax check and a separate acceptance test. Run the acceptance test before you start. It fails because the four Python modules are missing.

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

## Run and verify the change

1. Choose a configured model for each assignment. Each worker has up to 30 steps. Check the shared budget before approving. Hosted providers can receive project context and charge for calls. The draft makes no model calls.
2. Review **Verification plan**. For the starter, check that the two commands run the correct Python environment. The first checks syntax. The final test checks the four modules together. The acceptance script is visible in this teaching project.
3. Choose **Check assignments**. After reviewing the commands and project, approve work in temporary copies and start. Watch the worker states. A missing file or an extra edited file fails that assignment. Downstream workers need all their inputs.
4. Open the final acceptance output. A test reading of 400 kW arrives one hour late. It must be excluded. The baseline is 9 kW and the median is 5 kW. When the candidate improves the overall score but increases evening error, the service must return 9 kW.
5. Review the diff and the output digests. Kaos checks each worker’s file contents on the combined patch. Recheck if unrelated project files changed. Applying writes the reviewed changes to the local folder. It never deploys the service.

Learning follows your existing Factory setting. Active checks still run. This workflow uses built-in, versioned role procedures. It does not promote agents or change their procedures automatically.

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

See the [comparison protocol](../benchmarks/factory/science/protocol.md) for how we measure an assignment against General Factory.
