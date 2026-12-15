[Tutorials](README.md) / Agent runtime

# Follow a run in the dashboard

A run can look idle while a worker is waiting for a tool or approval. Follow the agent history to find the last completed action.

[![Follow a run in the dashboard](../../website/assets/tutorials/dashboard.webp)](https://www.kaosharness.com/learn/dashboard)

**[Watch the narrated tutorial (0:34)](https://youtu.be/3_MW8PBnXk0?t=194)** · [Read online](https://www.kaosharness.com/guides/dashboard) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/dashboard.md)

## Before you start

Install the UI dependencies. The screenshots use a disposable database seeded with sample agents. Keep the dashboard on loopback.

## 1. Preview sample data

Print the sample summary first. Then launch the interactive demo to explore without spending provider credits.

```
kaos demo --print
kaos demo
```

## 2. Follow the timeline

In Timeline, choose a wave and inspect one agent. Filter events to compare a write with a later checkpoint.

Open your own database with the first command below. Use the terminal dashboard from the same project when you prefer a text view.

```
kaos ui --db ./kaos.db
kaos dashboard
```

## 3. Compare parallel work

Open War Room. Check the agents and their activity. Look for proposed decisions when workers use the shared log.

Return to Dashboard and use Graph to inspect the relation between agents. If a custom database is empty, check the selected project path.

## 4. Inspect learning

Open RSI Studio for a project with completed conversations. Review the recorded evidence before acting on a recommendation.

A database containing only runtime agents can show no harness sessions. Open the database used for chat instead. Stop the local server with Control C.

```
kaos studio
```

## Check your result

The demo timeline contains multiple agents. An empty learning screen means the selected database has no matching conversations.

Match the dashboard to the database used by the run. If the expected agent is missing, check that path first.
