# Can a generated test detect a later regression?

We will run the four fixtures and prompts in [run.py](run.py) once per setup, in the order specified there. KAOS with learning on, KAOS with learning off and the Codex CLI all use GPT-6.1 Terra. Two trials can run concurrently. All receive the same user request. KAOS with learning on also requests a regression test in that turn. The harnesses differ in their instructions and tools. Each project begins with one passing test that misses the bug.

After the turn ends we run the project's tests. We replace the production file first with a faulty version, then with a valid alternative. Neither file is visible during the turn. **Detection** requires the tests to pass on the agent's edit, fail on the faulty version and pass on the valid alternative. We keep all trials and generated files, list infrastructure errors separately and record which tests KAOS validated. This measures coverage of the tests left in the project. It does not measure subsequent agent repairs or the correctness of every part of the initial edit.

The first faulty version reproduces the known recipient failure from the previous comparison. The other three are new. We expect a specific request for a test to improve detection. This small development sample cannot establish general performance.
