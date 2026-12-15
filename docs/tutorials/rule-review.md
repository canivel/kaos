[Tutorials](README.md) / Deterministic learning

# Resolve conflicting project checks

An earlier decision required retaining original photos. The project now needs to delete them after import. Two opposite rules on the same setting would block every edit.

[![Resolve conflicting project checks](../../website/assets/tutorials/rule-review.webp)](https://www.kaosharness.com/learn/rule-review)

**[Watch the narrated tutorial (0:35)](https://youtu.be/AMWPqHhV3Hw?t=336)** · [Read online](https://www.kaosharness.com/guides/rule-review) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/project-checks.md)

## Before you start

This demonstration uses two example settings checks in the Learning tab. Keep a copy of your project settings before changing a rule.

## 1. Read both decisions

One project check requires keeping original photos. A later decision requires deleting them. Open Learning to see which rule is active.

This example uses the retainOriginal field in studio.json. The two checks refer to the same file and key.

## 2. Identify the conflict

Kaos keeps the earlier rule active. The new one waits for review, even if automatic learning is on.

Read the conflict notice. If the earlier decision still applies, reject the new one.

## 3. Disable the old rule

If the requirement has changed, disable the old rule. The proposed replacement can now be enabled.

The original stays in your history. Disabling a rule never changes your project files.

## 4. Review the new scope

Enable the replacement. To propose this same setting elsewhere, choose Copy to project. The destination must approve it separately.

You can copy source or settings rules. Regression tests stay with their original project. Review team evidence separately from the local record.

```
kaos factory evidence
```

## Check your result

Only the intended setting is active. A copied rule stays pending in the destination.

Make the replacement active only after you confirm the new requirement. Copying a rule to another project creates a separate decision there.
