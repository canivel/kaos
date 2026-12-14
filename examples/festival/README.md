# Count a ticket once across two gates

[Watch the walkthrough](https://www.kaosharness.com/#factory) · [Open the plan](plan.json) · [Learn how a check qualifies](../../docs/app.md#software-factory)

Two offline scanners sync three scans in order. A17, B42, A17. Only two people entered. A filter that only removes consecutive duplicates misses the last A17.

| Assignment | Starts when | Expected result |
| --- | --- | --- |
| Count guests | Immediately | Count each ticket once, even at different gates. |
| Calculate capacity | Immediately | Show zero when the venue is over capacity. |
| Connect the board | Both patches are ready | Show 798 spaces for those three scans at an 800-person venue. |

Copy this folder to a scratch directory outside the Kaos repository. Use Python 3 and a configured Kaos model. Review the commands in `plan.json` and replace `local` with your model names. On Windows use your installed Python command in place of `python3`.

```sh
python3 -m unittest discover
python3 acceptance_test.py
```

The smoke test passes. The acceptance test fails on the original implementation. Run the approved plan from this folder.

```sh
kaos factory run plan.json --approve
kaos factory show RUN_ID
```

Read the diff and each attempt. If you want the changes, run `kaos factory apply RUN_ID --approve`, then `python3 board_test.py`. In Automatic learning mode, open a new build and ask Kaos to simplify ticket counting. A saved check can intervene if the edit counts scans again.

The video uses scripted edits with real verification so the first attempt always fails. Live models may solve the task immediately. The acceptance scripts here are visible in the project. Kaos keeps their commands out of the worker prompts.
