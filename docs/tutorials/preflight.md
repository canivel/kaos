[Tutorials](README.md) / Software factory

# Check a Factory assignment before spending model calls

While working on Kaos, we gave a worker an instruction Factory could never accept. A local check now catches that kind of conflict before the worker starts.

[![Check a Factory assignment before spending model calls](../../website/assets/tutorials/preflight.webp)](https://www.kaosharness.com/learn/preflight)

**[Watch the narrated tutorial (0:39)](https://youtu.be/mgcuNJKuRrk?t=50)** · [Read online](https://www.kaosharness.com/guides/preflight) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/app.md)

## Before you start

In a disposable folder, create tests/test_chat_recap.py and leave tests/test_chat_ack.py absent. Choose that folder in Software factory. You can inspect this example without starting a worker.

## 1. Check the assignment

We asked Kaos to fix its own chat summaries. The worker wrote a test, but the build stopped. We had asked it to change an existing test file.

Set the goal to improving chat summaries. Ask worker 1 to add a regression test in tests/test_chat_recap.py. Choose a test command that discovers both files.

```
python -m pytest -q tests/test_chat*.py
```

## 2. Find the conflict

Open Software Factory. Choose Check assignments. Kaos shows the worker and the protected file, without sending the task to a model.

The warning identifies the assignment and the existing path. Kaos checks file metadata locally. A request to read the test or run it should pass.

## 3. Give the test its own file

Choose Revise assignment. Give the new test a different file name. Make sure the test command includes both files.

Replace the highlighted path with tests/test_chat_ack.py. Leave the original file intact. Clear any unrelated edits before running a real build.

## 4. Review before running

Check the assignments again. The conflict is gone. This only checks the plan. You still need to approve the build, run the tests and review the patch.

Check again. The CLI accepts a JSON object with cwd and assignments. Each assignment needs a task. A conflict exits with status 1. An invalid plan reports an error.

```
kaos factory preflight plan.json
```

## Check your result

The revised plan shows no protected test edits. No builds started and neither test file changed.

A clean plan still needs verification. Existing tests stay protected even if the assignment uses wording Kaos does not recognize.
