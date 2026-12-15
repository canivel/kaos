# Play a game before you save the changes

[Watch the walkthrough](https://youtu.be/fOZNjpPtehA) · [Captions](../media/build-result.vtt)

A test can exit successfully even when the multiplayer server never started. In this example the test environment had no WebSocket library. The game needed one to connect two players. Here’s how to check both.

## Start a build

Open **Software Factory → Simple**. Choose **New folder** if your current folder belongs to another project. With a connected model, enter a request like this one.

> Build a multiplayer browser game with endless waves, bosses and upgrades. Let me play with a friend in a second tab. Include a README with a controls table. Use a self-contained index.html or a Node server with a start script and only ws as a dependency.

Leave **Preview supported web projects** checked and choose **Plan and build**. Only use trusted projects. The preview can run generated code locally. In **Advanced**, preview is opt-in for immediate builds. Scheduled builds never start a preview automatically.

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

On macOS, Node 26 or newer can run a changed server entry point such as `node server/index.js` with a changed package.json and browser page. The server must accept PORT and serve HTML at the root. The preview supports no runtime dependencies or a compatible ws version. Kaos downloads ws 8.23.2 from npm over HTTPS and verifies the archive digest when needed. It does not execute npm scripts. Other frameworks, dependency combinations and native apps require a manual launch. Follow the project README in a trusted folder and check that the app works before treating it as finished.

## Recover an older build

If a previous release reported that the resulting tree changed, inspect the destination folder first. For an eligible unlinked build, select **Recheck on current files**. Kaos reuses saved worker patches and runs the checks again in a temporary copy. File conflicts, missing checkpoints or policy changes can require a new build. Review the result before applying again.
