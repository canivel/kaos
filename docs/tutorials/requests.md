[Tutorials](README.md) / Software factory

# Check a long project request before starting a build

You want a trail guide that works offline. Your request includes example stops and one last instruction to add a regression test. Here is how to keep that instruction, check the file name and catch a conflict before a worker starts.

[![Check a long project request before starting a build](../../website/assets/tutorials/requests.webp)](https://www.kaosharness.com/learn/requests)

**[Watch the narrated tutorial (0:52)](https://youtu.be/ZOBpQMfUqx8?t=0)** · [Read online](https://www.kaosharness.com/guides/requests) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/factory-patterns.md)

## Before you start

Open Software factory in a disposable project with a test file you want to keep. Copy its relative path. Prepare sample stops with fictional place names.

## 1. Paste the full request

I'm building an offline trail guide. I pasted a long list of example stops. Kaos kept every line and tells me how much to remove.

Ask for an offline trail guide, include enough sample stops to exceed 4,000 characters and finish by asking for a regression test in the existing test file. Read the counter and scroll to the last line.

## 2. Shorten the examples

I'll remove a few sample rows. I have four thousand characters for the request. Kaos adds its planning instructions separately.

Remove repeated stops until the request fits. Keep any requirements about offline behavior, invalid stops and tests. You can use the full 4,000 characters for your instructions.

## 3. Inspect the assignment

I switch to Advanced. The last line still says to add a regression test. I can leave the single assignment empty and use the project goal.

Switch to Advanced. Check that the last line survived. For one worker, leave the assignment blank to use the goal. If you add workers, give each one a distinct task.

## 4. Find the file conflict

Check assignments catches a problem. That test file already exists, and Kaos protects it. This check runs locally, before any worker starts.

Choose Check assignments. Read the path in the warning and compare it with the test you want to keep. This step checks the plan without running the test.

## 5. Choose a new path

I change the request to name a new file. The path check passes. I still need to include the new test in verification and review what the worker builds.

Name a new test file that your project can discover. Check the assignments again. Set verification to run that test and the existing suite before starting the build.

## Check your result

Run Check assignments again. Confirm the warning about the existing test is gone. After the build, look for the new test in the changes and confirm it ran in the verification output.

Keep one example for each distinct behavior. Move long lists of sample data into a project file and tell the worker which file to read.
