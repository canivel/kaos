[Tutorials](README.md) / Memory and evaluation

# Search for a better harness

A harness search compares changes to how an agent works. Give the search a fixed evaluation target and keep final test data separate.

[![Search for a better harness](../../website/assets/tutorials/search-harness.webp)](https://www.kaosharness.com/learn/search-harness)

**[Watch the narrated tutorial (0:34)](https://youtu.be/2xiTj8Rql1Q?t=242)** · [Read online](https://www.kaosharness.com/guides/search-harness) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/meta-harness.md)

## Before you start

Configure a proposer and evaluation model. Use a disposable workspace and set a provider spending limit. The video uses CLI help and offline tests, without starting a paid search.

## 1. Bound the search

Choose a benchmark and start with one iteration and two candidates. Save the search agent ID from the background job.

Run the following command only when you are ready to spend provider credits.

```
kaos mh search -b text_classify -n 1 -k 2 --background
```

## 2. Watch progress

Replace the placeholder with the search identifier and inspect progress. Resume interrupted work with the same benchmark.

Use kaos mh resume SEARCH_ID -b text_classify only if the earlier run stopped.

```
kaos mh status SEARCH_ID
```

## 3. Inspect the candidates

Read the tradeoffs on the frontier. Choose a candidate identifier and inspect its source and trace before using it.

```
kaos mh frontier SEARCH_ID
kaos mh inspect SEARCH_ID HARNESS_ID
```

## 4. Validate the archive

Run lint and inspect the bootstrap statistics. Check uncertainty before drawing a conclusion from a short run.

The displayed tests exercise the local search implementation. They do not establish that any particular candidate is better.

```
kaos mh lint SEARCH_ID
kaos mh stats SEARCH_ID
```

## Check your result

The archive contains candidates you can inspect. If the comparison has little evidence, report that uncertainty and keep the incumbent.

Record which examples influenced the search. A result on those same examples measures development progress.
