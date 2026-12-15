[Tutorials](README.md) / Agent runtime

# Write, inspect and copy agent files

Two workers can use the same filename and still hold different content. Inspect the source agent before copying a result into another workspace.

[![Write, inspect and copy agent files](../../website/assets/tutorials/files.webp)](https://www.kaosharness.com/learn/files)

**[Watch the narrated tutorial (0:25)](https://youtu.be/3_MW8PBnXk0?t=36)** · [Read online](https://www.kaosharness.com/guides/files) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/runtime.md)

## Before you start

Complete Create a local agent first. Use the same directory and a new output file name. The leading slash refers to the agent’s virtual filesystem.

## 1. Save a rule

Write a short ticket rule into the gate agent. Check the path and file version in the response.

```
kaos write gate /rule.txt "count each ticket once"
```

## 2. Browse its files

List the root of the agent filesystem. Find the file and check its byte count.

```
kaos files gate /
```

## 3. Read the contents

Read the file through Kaos. Make sure it says to count each ticket once.

```
kaos read gate /rule.txt
```

## 4. Export one file

Copy the rule into a local text file. Open the copy with your editor and compare the text.

To copy back, reverse the arguments and choose a new agent path. Avoid overwriting files you still need.

```
kaos cp gate:/rule.txt ./rule.txt
```

## Check your result

The agent copy and local rule.txt contain the same sentence. If the copy is missing, check the directory from which you ran the command.

Read the destination after copying. An earlier version in the source may have the same name and a different result.
