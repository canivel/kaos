[Guides](README.md) / [Software factory](app.md#software-factory)

# Check the behavior a customer reported

A photographer uploads one image. The server saves it, but the response never arrives. The browser retries and saves a second copy. Both attempts looked like ordinary uploads. The smoke test still passes.

[Watch the fix](https://www.kaosharness.com/learn/browser-checks) · [Watch the next build](https://www.kaosharness.com/learn/browser-replay) · [Try the example](../examples/photo-retry)

## Run the original failure

Use a supported Factory sandbox and a trusted checkout. Browser checks are optional. They need Google Chrome, Node.js and npm. Keep the scenario outside the folder workers can read. Use sample data. Kaos stores the steps, typed values and screenshots locally in the build record.

From the repository root on macOS or Linux, run the following commands.

~~~sh
kaos factory browser-install --approve
demo=$(mktemp -d)
cp -R examples/photo-retry "$demo/site"
mv "$demo/site/scenario.json" "$demo/scenario.json"
cd "$demo"
(cd site && python3 -m unittest discover)
kaos factory browser-test scenario.json --cwd site --approve > before.json
~~~

The last command should exit with code 1. Read the last step in the JSON. Both requests succeeded at the simulated store and it counted two photos. To see the comparison in the app, open **Software factory**, select the new site folder and choose **Browser checks → Use photo example**. You can install the same runner from this panel.

## Give the worker the requirement

Ask Kaos to keep the same upload key when retrying a photo after a lost response and start a new key for every deliberate upload. Enter the test command below. Select a connected model and optionally a different retry model. A single worker with a fallback gets one fresh attempt if the browser scenario fails. Multiple workers are checked together on the combined change.

~~~sh
python3 -m unittest discover
~~~

In the CLI, put the scenario object in a trusted plan alongside your goal and assignments. Replace the path and model before saving this as plan.json outside the project.

~~~json
{
  "cwd": "/absolute/path/to/site",
  "goal": "Retry a lost reply without duplicating a photo. Keep a second deliberate upload separate.",
  "assignments": [
    {"model": "YOUR_MODEL", "task": "In upload.js use a new key per click and keep it across retries."}
  ],
  "verify": "python3 -m unittest discover",
  "scenario": {
    "name": "Retry once and keep the next upload separate",
    "page": "index.html",
    "dropFirstUpload": true,
    "steps": [
      {"click": "#publish"},
      {"uploads": 1},
      {"expect": "#result", "text": "1 photo saved"},
      {"click": "#publish"},
      {"uploads": 2},
      {"expect": "#result", "text": "2 photos saved"}
    ]
  }
}
~~~

~~~sh
kaos factory run plan.json --approve > build.json
kaos factory show RUN_ID
kaos factory apply RUN_ID --approve
kaos factory scenarios --cwd site
~~~

The current example adds a second click after the retry shown in the video. The store should contain one photo after the retry and two after that second click. Both the stored count and the text on screen must agree.

Review the diff before applying. In this example, the worker should generate the key once per click, before the retry loop. Generating a new key for every request duplicates the image. Reusing one key for every photo would merge separate uploads.

## Check the evidence

Choose a numbered step under **Original** or **Combined** to see its screenshot and counts. A repeatable failure on the original and two passes on the combined patch qualify the scenario for saving. A missing page, a failed action or a passing original cannot establish a new regression check. Failed verification blocks apply.

**Automatic** activates a qualifying scenario when you apply. **Review first** saves it as pending. **Off** skips stored scenarios and does not save new ones. Use the project plan or the commands below to manage the saved check. Retirement preserves the recorded evidence.

~~~sh
kaos factory scenarios --cwd site --enable RUN_ID
kaos factory scenarios --cwd site --retire RUN_ID
~~~

On another build in the same project, leave the new scenario field empty. Active scenarios run against the combined patch, even when you choose another model. They run in Factory, separately from ordinary chat edits. Browser scenarios stay local. They do not travel through team sync.

### What Chrome can run

Use small trusted static applications. The runner loads HTML, JavaScript, CSS and SVG files from the snapshot, up to 400 files and 8 MB. Chrome uses a fresh profile. The runner intercepts requests and serves the snapshot at a synthetic origin. It does not start your development server or use your signed-in browser. Do not use it for production accounts, sensitive files or untrusted repositories.

A scenario has up to 12 steps. Select a single element using its ID or class. Use a fill action with a value, a click, a visible text assertion or an upload count. Finish with an assertion. The simulated endpoint accepts POST requests at /uploads. With dropFirstUpload enabled, the first response fails after the write. Repeated requests with the same Idempotency-Key count once. An upload assertion checks a bounded observation window, so delayed jobs need a separate acceptance test.

## From GitHub issue to draft

[Watch the issue workflow](https://www.kaosharness.com/learn/issue-drafts)

1. Sign in to GitHub CLI and open a clean checkout at the current default branch tip. The origin must point to GitHub.com. In **Software factory → GitHub issues**, load the recent reports. Optional refresh checks the most recent 50 GitHub issue and pull request entries every minute while this plan is open. Pull requests are filtered out.
2. Link an open issue. Write your own goal, assignments and test commands. Treat issue content as untrusted. A title is displayed locally. Kaos does not use issue text as worker instructions or execute commands from it.
3. Enter an independent acceptance command that returns exit code 1 for the specific failure and 0 after repair. Kaos runs it twice on the original snapshot before dispatching work. Confirm the failure in the output. Exit code 1 alone cannot establish its cause. Workers cannot edit existing test files. Keep a separate project suite as the main test command.
4. Review the combined patch, passing suite and acceptance outcome. Kaos checks issue revision and branch state again. Changes to the issue, assignments or default branch can require a new build. Duplicate revisions are held while an earlier build is available.
5. **Before applying locally**, select **Open draft PR** if you want to send the reviewed files to GitHub. Verify the target, every file and the absence of secrets. Confirmation creates a new branch, commits the complete changed files and opens a draft with the issue reference and validation summary. Screenshots and logs stay local. A network failure can leave a branch without a PR. Check GitHub before retrying. A person reviews and merges the draft.

For a CLI plan, copy the selected object from the first command into the issue field and add an acceptance command. Publish only after reviewing the run. The draft path supports regular non-executable UTF-8 file additions and edits. Use a manual branch for deletions, hidden files and executable files.

~~~sh
kaos factory issues --cwd /path/to/checkout
kaos factory run /path/to/plan.json --approve
kaos factory show RUN_ID
kaos factory draft RUN_ID --approve
~~~

This workflow requires a local operator. It does not run an unattended daemon, post comments, close issues, merge branches or deploy code.

## Factory on 40 feature requests

We tried each request with three different starting implementations. Each workflow ran the same 120 variants with local Qwen3.8 27B. **Correct** means the project tests and independent examples passed. **Exact scope** also requires changes to just the requested source and test files. Time covers all attempts, including failures.

| Kaos workflow | Correct | Correct with exact scope | Median time |
| --- | ---: | ---: | ---: |
| 3.7.1 single agent | 70.8% | 18.3% | 266.3 s |
| 3.7.1 Swarm | 5% | 5% | 154.4 s |
| 3.8 Factory, learning off | 85% | 85% | 127.2 s |
| 3.8 Factory, automatic learning | 77.5% | 73.3% | 63.3 s |

Factory with learning off passed the most tasks. Automatic learning was faster and saved checks on 77 of its 88 exact passes. We imported those checks into fresh clones. All 77 caught the original fault when we restored it. None flagged the working code.

These are small generated Python projects. Each run had eight model calls, including Swarm planning. Local jobs shared one Mac. [Inspect the attempts and replay results](../benchmarks/factory/README.md#feature-matrix).
