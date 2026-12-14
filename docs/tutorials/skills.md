[Tutorials](README.md) / Memory and evaluation

# Save and score a reusable skill

[![Save and score a reusable skill](../../website/assets/tutorials/skills.webp)](https://www.kaosharness.com/learn/skills)

**[Watch the narrated tutorial (0:30)](https://www.kaosharness.com/learn/skills)** · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/skills.md)

## Before you start

Start with an empty skills library. Replace the sample number with the skill ID returned by your own save command.

## 1. Create a template

Save a recount skill. Give it a searchable description and leave the file name as a parameter.

```
kaos skills save -n recount -d "Count ticket scans" -t "Count unique IDs in {file}"
```

## 2. Find the skill

Search for ticket. Match the description and template before copying the skill identifier.

```
kaos skills search "ticket"
```

## 3. Fill the parameter

Pass the scans file as a parameter. Read the rendered instruction and check that the placeholder was replaced.

Rendering creates an instruction. You still need to perform the work and verify its output.

```
kaos skills apply 1 -p file=scans.json
```

## 4. Record a real outcome

After verifying the count, record success and quality. For a failed attempt, record failure and the observed score.

The clip records a sample success. Use --fail --quality 0 for an unsuccessful attempt. Reopen kaos skills ls to inspect the totals.

```
kaos skills outcome 1 --success --quality 1
```

## Check your result

The rendered text refers to scans.json and the library reflects the recorded outcome. Missing parameters need a value for every template field.
