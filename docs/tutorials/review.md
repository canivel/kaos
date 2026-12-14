[Tutorials](README.md) / Memory and evaluation

# Review learning depth and recurring failures

Repeated failures can reveal a gap between what the agent learned and what the next task requires. Start with the evidence from the relevant sessions.

[![Review learning depth and recurring failures](../../website/assets/tutorials/review.webp)](https://www.kaosharness.com/learn/review)

**[Watch the narrated tutorial (0:31)](https://youtu.be/2xiTj8Rql1Q?t=65)** · [Read online](https://www.kaosharness.com/guides/review) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/neuroplasticity.md)

## Before you start

Use a disposable database with recorded activity. This walkthrough previews changes. A small sample may have no recurring failure.

## 1. Inspect learning depth

Review the current lesson allowance and supporting evidence. Wait for enough scored work before increasing it.

For a project conversation, review recommendations in Learning. Change depth deliberately using kaos lessons depth with the selected level.

```
kaos lessons depth
```

## 2. Preview a review cycle

Run a dry review cycle. Look at the number of episodes, skills and memories included in the analysis.

Use kaos dream runs to locate the digest. A dry run can write a run record without applying proposed weight changes.

```
kaos dream run --dry-run --no-print-digest
```

## 3. Look for repeats

Filter for failures that occurred at least twice. Investigate the earliest decisive error before changing a rule.

For an agent with a recorded failure, see kaos dream localize --help for the required identifier and options.

```
kaos dream failures --min-count 2
```

## 4. Review consolidation

Read pending merge proposals and compare their source evidence. Leave unrelated entries separate.

Use kaos dream merges --help to inspect review actions. Apply a cycle with kaos dream run --apply only after reviewing the intended effects.

```
kaos dream merges
```

## Check your result

You can distinguish an empty proposal list from a failed cycle by inspecting the run record and episode counts.

Compare failures with similar inputs. A new requirement may need its own check rather than a change to an earlier rule.
