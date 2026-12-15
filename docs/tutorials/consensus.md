[Tutorials](README.md) / Agent runtime

# Compare competing patches with tests

Two plausible patches can disagree on an edge case. Run the same independent test against both before you choose which change to keep.

[![Compare competing patches with tests](../../website/assets/tutorials/consensus.webp)](https://www.kaosharness.com/learn/consensus)

**[Watch the narrated tutorial (0:35)](https://youtu.be/3_MW8PBnXk0?t=264)** · [Read online](https://www.kaosharness.com/guides/consensus) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/harness.md)

## Before you start

Use a clean scratch Git repository with a failing test, two signed-in agents and a configured sandbox. The recording shows the CLI and scripted integration tests.

## 1. Set a common test

Give both agents the same task and verification command. Use the preview option to keep the original workspace unchanged.

This example assumes calc.py subtracts instead of adding and the project tests catch it. Replace the verifier with your own suite.

```
kaos consensus "Fix addition in calc.py" --agents claude,codex --verify "python3 -m unittest discover" --no-apply
```

## 2. Check the race

Inspect each test result. The passing patch takes priority. If several pass, the reviewer compares anonymous candidates.

This source test verifies that only the correct implementation lands in a disposable repository.

```
python -m pytest -q tests/test_harness_consensus.py::test_race_applies_the_only_passing_candidate
```

## 3. Try a revision round

Use converge to let agents revise after seeing other attempts. Limit the rounds to control provider usage.

```
kaos consensus "Fix addition in calc.py" --agents claude,codex --mode converge --rounds 2 --verify "python3 -m unittest discover" --no-apply
```

## 4. Review before applying

Read the winning diff and the test evidence. Apply the reviewed change locally and run the original verifier again.

Preview leaves your project unchanged. Inspect the candidate diff in its session files. Running again without --no-apply starts a new competition and may choose a different result.

## Check your result

The preview reports the candidate and leaves the working tree unchanged. A later applied fix must pass your own tests.

Inspect the diff as well as the verdict. A candidate that weakens the test is not a valid solution.
