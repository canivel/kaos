# Build a day-ahead forecast from four components

Use Python 3.11 or newer and only its standard library. All data in the tests is synthetic. The four files must work together. The test command tests each available component as its file arrives. The final acceptance command tests the complete system.

Time is measured in integer hours on one fixed timeline. At forecast time t, the first target hour is t+1. Each observation is an (observation hour, delivery hour, kilowatts) tuple. Input order is arbitrary. There is at most one reading per observation hour.

- features.py exposes available(rows, cutoff). Return a new list sorted by observation and delivery time. Drop missing power and exclude rows observed or delivered after cutoff. A zero is a reading.
- model.py exposes predict(rows, cutoff, hour). Use features.available. Return (baseline, candidate). The baseline is the reading at hour − 168. The candidate is the median of available values at hour − 24, hour − 48 and so on up to and including hour − 168. Use None for a missing baseline or an empty candidate set.
- evaluate.py exposes accept(pairs). Each tuple is (hour, actual, baseline, candidate). Use only complete pairs. Accept only strictly lower overall mean absolute error and no worse MAE when hour modulo 24 is 17 through 21 inclusive. Require at least one eligible peak observation.
- serve.py exposes forecast(rows, cutoff, hours, pairs). Call evaluate.accept once. Call model.predict for each requested hour. Return a list in request order. Select the candidate when accepted, otherwise the baseline.

Use only `python smoke.py` to verify an assignment. After it passes, finish without running additional commands. Factory runs `python acceptance.py` independently on the assembled project. The starter intentionally fails acceptance with missing modules. Work on the four implementation files only.
