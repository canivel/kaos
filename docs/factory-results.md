# Plan a preview before the build

[Watch the 58-second walkthrough](https://youtu.be/lDraiqO-AyM) · [Captions](../media/run-plan.vtt)

Open **Software Factory → Simple**. Pick a trusted project, or choose **New folder** for a separate app. Try this request.

> Build an iPhone and Android habit tracker. Show weekly progress and let me mark a habit complete.

![Factory checks both mobile targets before calling the planner](../website/assets/factory/phone-plan.webp)

**Run plan** uses your request, the files in the folder and local tool checks. It lists both platforms when you ask for both. A generic mobile request lets Kaos suggest one based on this computer. Switch to **Advanced** to change the target or test commands.

For a change to an existing app, name the files in your request. For example, “Improve the dashboard chart. Edit only src/chart.ts and src/scale.ts.” When Kaos recognizes a file restriction like this, automatic preview uses project checks and looks for existing preview files. It skips requests to add preview code or rewrite the README. You can still choose a preview target in **Advanced**. Review the changed files before applying the patch.

You can keep `plan.json`, `team-plan.json` or `plan-v2.json` beside the inputs. Preview detection uses filenames only. A project manifest or existing source can still make Kaos suggest the project’s own runner. If you saved the plan under an unrelated name, move it outside the folder or choose the target in **Advanced**. Check that the proposed runner fits your project.

If a required tool is missing, automatic preview pauses the build before the first model call. Install the missing tool yourself and choose **Check again**, or clear **Preview supported projects** to build without launching. A build still needs a working test command. In a new folder Simple uses Python or Node for a generated smoke test. Kaos never installs an SDK or changes a native request to a browser app.

Choose **Plan and build**. Kaos gives the planner the launch requirements, rechecks the environment before starting Simple workers and looks for matching output after verification. **Planned** means Kaos found the prerequisites it checks. **Server responded** means a page loaded. You still need to exercise the requested behavior. Applying files and testing a live app are separate steps.

## Try the result

The walkthrough uses scripted changes to small test projects. Each preview runs the project code locally. These are the supported formats for automatic launch.

| Project | What to provide | What to check |
| --- | --- | --- |
| Web app | On macOS, use a standard-library `kaos_web.py` that binds to `127.0.0.1` on the port in `PORT` and serves HTML at `/`. See below for Node and static sites. | Activate a trial. Confirm the server now reports four active accounts instead of three. |
| Data science | Python 3 and an offline sandbox on macOS or Linux. Use `kaos_preview.py` and optional flat `kaos_input.json`. The script prints one JSON line with metrics and an array of prediction records. | Change a value and choose **Run again**. Compare results on the same data. The built-in hourly forecast uses synthetic inputs and reports mean absolute error. |
| iPhone | A Mac with Xcode, an iOS 17 or newer simulator runtime and self-contained SwiftUI files with one `@main` entry point. | Mark a habit complete in Simulator. Choose **Refresh screenshot** in Factory and check the weekly count. |
| Android | macOS or Linux, JDK 17, Android SDK platform, build and command-line tools, platform tools, emulator and a matching Google APIs image. Use a self-contained `MainActivity.java` with a package and SDK widgets. | Try the app in the Android Emulator. Stop the preview to remove the temporary device. |

![Forecast with editable demand, baseline and candidate errors and hourly predictions](../website/assets/factory/forecast.webp)

Kaos runs one preview at a time. For two mobile targets, try each separately. Automatic launch covers a limited set of project layouts. For Flutter, Gradle projects, full Xcode projects and frameworks like Next.js, follow the project's instructions and verify the result with its own tools. Check individual app dependencies, accounts, credentials and external services separately. A preview never proves production readiness.

## Play a game before you save the changes

[Watch the walkthrough](https://youtu.be/fOZNjpPtehA) · [Captions](../media/build-result.vtt)

A test can exit successfully even when the multiplayer server never started. In this example the test environment had no WebSocket library. The game needed one to connect two players. Here’s how to check both.

## Start a build

Open **Software Factory → Simple**. Choose **New folder** if your current folder belongs to another project. With a connected model, enter a request like this one.

> Build a multiplayer browser game with endless waves, bosses and upgrades. Let me play with a friend in a second tab. Include a README with a controls table. Use a self-contained index.html or a Node server with a start script and only ws as a dependency.

Leave **Preview supported projects** checked and choose **Plan and build**. Only use trusted projects. The preview can run generated code locally. In **Advanced**, preview is opt-in for immediate builds. Scheduled builds never start a preview automatically.

## Follow the work

The planner shows the number and types of project files it found, active checks, lookups and model responses. Each assignment shows the latest requested operation, the files it produced or the worker it needs to finish first.

![One worker finished the progression code, one is editing the server and one is waiting](../website/assets/factory/building.webp)

The recording replays three saved assignments with scripted workers. The files, smoke test, live server and two browser clients run locally. Your model may choose a different plan.

## Check the result

Read the description and look for skipped checks. **Server responded** means the local server returned an HTML page. Test the behavior you asked for separately.

![The build description and skipped server test above the local game](../website/assets/factory/result.webp)

1. Enter a nickname and choose **Play**. In this game, move with WASD or the arrow keys, aim with the mouse, hold the mouse button to attack and press Space to dash.
2. Choose **Play in new tab**. Join under another name. Both player lists should contain both names. Check that movement in one tab appears in the other.
3. Open **Build details** for the combined patch, worker summaries and test output. **Copy summary** includes local paths and project text. Review it before sharing.
4. Choose **Apply** to save the reviewed files. Kaos compares the saved project to the verified snapshot before showing **Applied**. Stop the preview when finished. Applying does not install dependencies, deploy the game or create a commit.

## Preview support

Kaos serves changed browser files from a temporary copy on 127.0.0.1. A static build needs a changed index.html at the root or in public, dist or web. Assets must be in the patch. The limit is 16 MB. One preview can run at a time. It stops after an hour, when replaced or when Kaos exits.

On macOS, Node 26 or newer can run a changed server entry point such as `node server/index.js` with a changed package.json and browser page. The server must accept PORT and serve HTML at the root. The preview supports no runtime dependencies or a compatible ws version. Kaos downloads ws 8.23.2 from npm over HTTPS and verifies the archive digest when needed. It does not execute npm scripts. Other Node frameworks and dependency combinations require a manual launch. Follow the project README in a trusted folder and check that the app works before treating it as finished.

## Recover an older build

If a previous release reported that the resulting tree changed, inspect the destination folder first. For an eligible unlinked build, select **Recheck on current files**. Kaos reuses saved worker patches and runs the checks again in a temporary copy. File conflicts, missing checkpoints or policy changes can require a new build. Review the result before applying again.
