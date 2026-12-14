[Tutorials](README.md) / Deterministic learning

# Protect individual configuration fields

An application can keep every setting except the one that matters. A field check targets the exact file, key and value while allowing unrelated configuration changes.

[![Protect individual configuration fields](../../website/assets/tutorials/fields.webp)](https://www.kaosharness.com/learn/fields)

**[Watch the narrated tutorial (0:33)](https://youtu.be/AMWPqHhV3Hw?t=76)** · [Read online](https://www.kaosharness.com/guides/fields) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/project-checks.md)

## Before you start

Create options.json in a scratch project. Use a JSON file with the three starting fields shown below. Kaos also supports TOML and YAML settings.

## 1. Create a baseline

Start with thirty days of history, drafts enabled and the title Weekly. Save the original file before asking for a change.

```
{"days":30,"drafts":true,"title":"Weekly"}
```

## 2. Specify the fields

Tell Kaos the days field must be seven and drafts must be false. Ask it to preserve the title.

Use the exact key names. Kaos reads the expected types and values from the corrected file, so inspect the resulting JSON.

## 3. Check the scope

Look for two separate checks in Learning. Confirm that the rules cover the changed fields and leave the title alone.

## 4. Test one violation

Change only drafts back to true and run Check session changes. Read the failing field, then restore it to false.

Changing key order should leave both checks passing. A string containing false is different from a Boolean.

## Check your result

Only drafts fails in the experiment. If neither check appears, verify that both values actually changed during the original correction.

A Boolean and a number can look equivalent in some languages. Confirm the file stores the type the application expects.
