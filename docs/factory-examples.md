# Test a requirement before applying a build

Private Kaos 4.0 trial. The planner can propose small input and output examples during its existing planning call. The coordinator runs them on the combined patch in a separate offline copy. The model can misunderstand a requirement. Review the examples when the proposed answer looks wrong.

## Try one correction and a later refactor

In a disposable folder, save this as `resume.py`.

```python
def advance(current, received):
    return current + received
```

In Software Factory, open the folder in Simple and enter this request.

> Fix advance(current, received) in resume.py. These are positions in the same upload. Keep whichever position is larger. A duplicate acknowledgment must leave the position unchanged. An earlier acknowledgment must never move the position backward.

Kaos can plan and run checks with the build. For a repeatable exercise, use Advanced and choose **Suggest plan**. Expand **Acceptance examples** on the assignment. Check the proposed calls or paste these examples.

```json
[
  {"file":"resume.py","call":"advance","args":[3,3],"expect":3},
  {"file":"resume.py","call":"advance","args":[5,2],"expect":5},
  {"file":"resume.py","call":"advance","args":[2,7],"expect":7}
]
```

1. Review the project test command. Keep your own acceptance command if you have one. A working test suite remains required. In a new project Simple can ask a worker to supply a smoke test.
2. Run the build. Look under **Verification** for the file, function, inputs, expected answer and result. A missing export or a runtime error leaves the example unverified. A wrong return value fails the check.
3. If the expected answer is wrong, choose **Review examples** on the blocked local build. Edit the JSON and choose **Recheck saved changes**. Kaos checks the existing patch again without calling the model. This cannot remove an active saved rule. Linked issues and scheduled jobs need a new approved plan.
4. Apply only after reviewing the patch. With learning enabled, Kaos can save up to three new examples per build that reproducibly failed on the original implementation and passed on the combined change. It repeats the comparison, checking for stable output. A missing original function cannot establish a previous failure.
5. Open the same project, ask another model to refactor the function and leave the examples empty. An active saved check runs on the combined result. A real change to the requirement can justify retiring the old examples. Review or retire a set together in the project checks panel or with the CLI.

## Scope and limits

- The supported interface is a named, deterministic Python or JavaScript function with JSON arguments and a JSON-compatible return value. Use project-relative Python, JS, MJS or CJS files. Each assignment takes at most three distinct inputs within 4 KB of compact JSON. Use synthetic data. Run records and the local evidence store contain the examples.
- The runner checks for an offline sandbox and the required Python 3 or Node executable before starting workers. It obtains command permission at runtime. Examples cannot supply shell commands. The coordinator keeps expected answers outside the project and compares results itself. A targeted repair can receive the failing case if enabled. Avoid functions with side effects or console output.
- A planner can omit examples. Use an existing test command or [browser scenario](factory-38.md) for a service, user journey or unsupported language. The planner does not generate browser, simulator or model-quality tests automatically.
- A disagreement with a passing owner test requires review. A passing planner example alone cannot establish that all requirements were met. Automatic learning activates qualified examples after apply. Review mode holds them pending. Off still verifies new examples but skips saved ones and stores no new rules.
- For a short specification, explicitly ask Kaos to follow a document such as `Follow requirements.md`. The native planner and workers can use one requested project-root text document up to 1,500 bytes, subject to read permissions, hooks and credential filtering. Larger documents remain available through normal project tools. Simple charges planning against the same conversation limit as implementation.

## Terminal and MCP

The `examples` field belongs to each assignment in a [Factory plan](cli-reference.md#kaos-factory). Keep commands and approval outside the examples. For a failed local build, put one list per assignment in `revised.json`. For one worker the outer list contains one list of example objects.

```sh
kaos factory show RUN_ID --summary
kaos factory recheck RUN_ID --examples revised.json --approve
kaos factory examples --cwd .
kaos factory examples --cwd . --enable RUN_ID
kaos factory examples --cwd . --retire RUN_ID
```

The read-only MCP tool `harness_factory_show` includes `example_results` when available. It omits arguments, expected values and raw function output. [See how we evaluated the feature](../benchmarks/factory/products/outcome-results.md).
