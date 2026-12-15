# Try the Data Science workflow in Software Factory

**3.12 development preview.** This checkout includes an eight-stage local workflow for day-ahead electricity demand. The released 3.10 app does not contain it. The stages are built-in statistical procedures. No language model, remote service, autonomous agent training or production deployment is involved.

[Watch the narrated run](../media/forecast.mp4) · [Captions](../media/forecast.vtt) · [Try chat-based verification](factory-verification.md)

To have agents write the forecasting service, select **Build with specialists** and follow the [four-agent guide](factory-specialists.md).

## Forecast tomorrow’s electricity use

With the desktop dependencies installed, run `PYTHONPATH=. python scripts/forecast_preview.py` from this checkout. The preview stores its runs under `~/.kaos-forecast-preview`. You can also open **Software Factory → Data Science** in a source build.

1. Review the objective. At midnight predict the mean power in kW for each of the next 24 hours. Choose **Step through**. Use **Next stage** to move forward or **Run remaining** to finish. **Run forecast** approves all stages together.
2. Inspect **Data audit**. Kaos verifies the source files and records the input hash, training dates, validation dates and the start of the final test. The training period ends on June 8, 2010. The final test starts September 1.
3. Open **Exploration**. The hourly chart uses training readings only. Missing values stay missing. No future readings fill earlier gaps.
4. Inspect **Baseline**. For each hour, predict the reading from exactly seven days earlier. Both methods are scored only where the target and that reference are available. Incomplete final days are excluded. At least 80% of hours overall and 80% of evening hours must be paired.
5. Compare the **Training** results. Kaos fits an hourly median and a weekday-by-hour median. The third method averages the weekday median with the median of available readings at that hour over the previous week. The lowest validation mean absolute error (MAE) over 84 days selects the candidate. The initial four-week validation window had only 64% paired coverage. We extended validation while keeping the same coverage requirement and test dates.
6. Select **Holdout**. Each day uses only observations available at midnight. Prior test days become available as time advances. The selected model must lower overall MAE without increasing MAE from 17:00 through 21:59.
7. Inspect **Serving** for the saved model reload and a delayed-reading replay. Then open **Monitoring**. The preview compares test error against 125% of validation error, simulates a drift alert and replays a rollback in memory. It does not send alerts or deploy anything.
8. Select a finished stage to revisit its evidence. **Run details** includes the run ID, model parameters and a sample of observed and predicted values. Keep that report private when using your own data. A paused run depends on the current Desk process. Restart interrupted runs from the beginning.

![The candidate passed both holdout checks](../website/assets/factory/review.webp)

## See why a lower average can still fail

Select **Try July data** and then **Run forecast**. The candidate improved average error over 670 paired hours but made evening forecasts worse. Kaos blocked serving and kept the prior method.

![The July run stopped at the holdout check](../website/assets/factory/july.webp)

| Test window | Paired hours | Last week MAE | Candidate MAE | Evening MAE, last week → candidate | Decision |
| --- | ---: | ---: | ---: | ---: | --- |
| September 1 to November 25, 2010 | 1,884 | 0.628 kW | 0.440 kW | 0.907 → 0.628 kW | Review |
| July 7 to August 3, 2010 | 670 | 0.475 kW | 0.419 kW | 0.484 → 0.538 kW | Block |

Run `PYTHONPATH=. python benchmarks/factory/demand.py` to replay [12 disjoint test periods](../benchmarks/factory/demand-results.json) from this household’s earlier history. Ten passed. July failed the evening guard. August had insufficient paired coverage. These are periods in one series. They cannot establish generalization to other households or the relative performance of different coding agents.

## Use your own project

Put a regular UTF-8 file named `demand.csv` in the project root. Use the exact columns below, increasing by one recorded clock hour per row. You need at least 168 complete days, at most 100,000 rows and at most 4 MB. Use a fixed hourly timeline and leave missing values blank. The preview assumes delivery by the end of each hour. Normalize offsets, daylight saving transitions and delayed feeds before using this format.

```csv
hour,kw
2024-01-01T00,1.42
2024-01-01T01,
2024-01-01T02,1.18
```

In **New build**, choose the folder and describe an electricity forecast. Review the suggestion and choose **Use demand.csv**. The last 28 complete days are reserved for testing. The preceding 84 days are for validation. Earlier readings train the model. Choosing the UCI example always uses bundled data.

## Use the CLI

```sh
kaos factory workflow "Forecast hourly electricity demand" --cwd .
kaos factory forecast
kaos factory forecast --approve LOCK
kaos factory forecast --show RUN_ID
kaos factory forecast-predict RUN_ID inputs.json
```

Copy the preview’s lock into the approval command. Use `--project PATH` or `--peak` on both preview and approval for the local file or July example. A changed input requires a fresh preview. Blocked runs return a nonzero exit status. For prediction supply a JSON object with `weekday` (Monday 0 through Sunday 6) and `week` (168 consecutive kW readings ending at midnight, oldest first, with null for unavailable values). The local predictor returns 24 values. Only runs that passed the checks can serve predictions.

The sample adapts Georges Hebrail and Alice Berard’s [Individual Household Electric Power Consumption](https://doi.org/10.24432/C58K54), UCI Machine Learning Repository, under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). We averaged complete 60-minute hours, kept partial hours empty and split the series by date. [Provenance and checksums](../kaos/harness/demand/provenance.json).
