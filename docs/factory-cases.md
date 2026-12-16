# Catch a missing boundary case

[![Kaos suggests cases for a minimum charge](../website/assets/tutorials/cases.webp)](https://youtu.be/caY03zxhx0Q)

[Watch the one-minute walkthrough](https://youtu.be/caY03zxhx0Q) · [Captions](../media/cases.vtt)

The price is three credits per parcel, with a minimum of nine per shipment. Here, even a shipment with zero parcels incurs the minimum. If your policy differs, adjust the examples first.

## Reproduce the mistake

In an empty, trusted folder, create three files. This example needs Python 3.

**pricing.py**

```python
def total(n):
    return n * 3
```

**smoke.py**

```python
import pricing
assert pricing.total(12) == 36
```

**acceptance.py**

```python
from pricing import total
assert total(0) == total(1) == total(3) == 9
assert total(4) == 12
```

Run `python3 -B smoke.py` and `python3 -B acceptance.py`. The first passes. The second fails because the price drops below nine for small shipments. On Windows, use `python` if that is the command for Python 3.

## Plan the change

1. Open Software Factory and select **Advanced**. Choose the folder. Ask for “Three credits per parcel with a minimum of nine per shipment.”
2. Enter “Edit only pricing.py. Preserve total and apply the minimum charge.” Choose **Check assignments**. This reads the brief and checks explicit edit paths. It starts no models or tests.
3. Choose **Add to criteria** and edit **What to verify**. Enter “Check 0, 1, 3 and 4 parcels. Expect 9, 9, 9 and 12 credits.” Your own criteria replace the default prompts. You can use any project or test language.
4. Set the test command to `python3 -B smoke.py`. Set the independent acceptance command to `python3 -B acceptance.py`. Review the model, budget, permissions and commands before you start.
5. Check the diff and both results. A valid implementation is `return max(9, n * 3)`. The demonstration uses a scripted worker and real local tests. Your model may produce a different implementation. Applying the patch is a separate decision.

## Use the same inspection through CLI or MCP

Save the following as `plan.json` in that folder. Run `kaos factory preflight plan.json` there, or supply the object to `harness_factory_preflight` using an absolute folder path.

```json
{
  "cwd": ".",
  "goal": "Charge a minimum of nine credits.",
  "assignments": [{"task": "Edit only pricing.py. Update total."}]
}
```

The optional `suggestions` array explains the cases. A clear preflight checks protected test paths only. It cannot confirm test coverage or correctness.

## What happens automatically

For a single worker, Kaos considers both the request and the assignment. For several workers, each sees suggestions derived from its own assignment. When a worker has no custom criteria, Kaos may include up to two short review prompts. Full-turn and issue-linked builds omit these automatic hints. Suggestions currently recognize common English phrases about limits, order, repeated operations, time, empty inputs and isolation. They never become test commands, learned rules or evidence on their own.

If a specialist’s isolated draft fails, Kaos keeps the first failure category when switching to tools. It leaves the rejected draft out of the project. With a separate acceptance test, a complete verified single-file write can end that assignment early. Existing permissions, final tests and the original budget still apply. A model can exhaust the budget without fixing the problem.
