[Tutorials](README.md) / Software factory

# Pause, resume and apply safely

If you need to stop a build midway, completed patches can still be useful. Review what finished and what changed in your project before resuming.

[![Pause, resume and apply safely](../../website/assets/tutorials/resume.webp)](https://www.kaosharness.com/learn/resume)

**[Watch the narrated tutorial (0:34)](https://youtu.be/MHv93mlw5cQ?t=147)** · [Read online](https://www.kaosharness.com/guides/resume) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/app.md) · [Example files](https://github.com/canivel/kaos/tree/main/examples/festival)

## Before you start

Start a Festival build with dependent workers. The example uses scripted edits to show a completed recovery and review.

## 1. Pause scheduling

Choose Pause during execution. Active workers can finish their approved attempts while new assignments wait.

From another terminal, use the identifier from the first command. Replace RUN_ID throughout this lesson.

```
kaos factory list
kaos factory pause RUN_ID
```

## 2. Review the saved state

Open the paused build and inspect its completed patches. Check the folder, models, budget and permissions before continuing.

```
kaos factory show RUN_ID
```

## 3. Resume and verify

Choose Resume build and approve the commands again. Wait for combined verification and inspect the patch.

After interruption, unfinished work can restart from a saved snapshot. If the project or verification settings changed, create a new plan.

```
kaos factory resume RUN_ID --approve
```

## 4. Apply locally

Select Apply only after you have inspected the changed files and the tests. Review the local changes before making a commit.

If an apply was interrupted, inspect the working tree first. Never repeat an uncertain write without checking its result.

```
kaos factory apply RUN_ID --approve
```

## Check your result

The build shows Applied and the intended files exist in the project. Verify with the acceptance command before committing.

A changed working tree or permission policy can invalidate a saved build. Start a new plan if Kaos cannot verify the original inputs.
