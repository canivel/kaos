[Tutorials](README.md) / Software factory

# Retry one worker when an import fails

A bird journal opens without errors, but the first attempt to save a sighting fails. The test expects record. The worker wrote append_item. Find the responsible worker, keep the working code and verify the corrected journal.

[![Retry one worker when an import fails](../../website/assets/tutorials/missing-export.webp)](https://www.kaosharness.com/learn/missing-export)

**[Watch the narrated tutorial (0:56)](https://youtu.be/BjmRFUG8Hgo?t=0)** · [Read online](https://www.kaosharness.com/guides/missing-export) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/factory-recovery.md)

## Before you start

Use Kaos 3.14.6 or later. Prepare an isolated copy of your project with a project test and an independent final test. Open Software factory and choose Advanced.

## 1. Assign the two files

I want one entry per bird. One worker cleans up the name. The other saves it. Here I’m using scripted workers so we can reproduce a specific mistake.

Give the first worker species.py to normalize names. Have the second edit journal.py and use the first result. Include the required public name record in your assignment.

## 2. Check an actual save

The first test loads both files. The final test actually saves a sighting. To do that, it needs a function called record.

Let the project check load both files. In a separate script import record from journal and save the same species with two different spellings. Use this script as the final acceptance test.

## 3. Choose whether to retry

I’ll turn on Retry once. This lets Kaos try again within my original budget. If I leave it off, I can inspect the failure myself.

Select Retry once if you want Kaos to repeat affected work within your limit. Leave it off to review the initial failure yourself.

## 4. Read the diagnosis

The second worker called the function append item. The file loaded, but the final test couldn’t import record. Kaos identified worker two and kept worker one’s result.

A file can load even if the caller cannot import a name. Look for a missing export in the result. The retry reminder omits the test output and expected name.

## 5. Inspect the combined patch

The retry corrected the public name. Now the final test can save a bird and confirm that a second sighting won’t add a duplicate. I can review the changes before applying them.

Check that the first worker was retained and the second worker ran again. A successful retry still needs review. CLI users can run kaos factory show RUN_ID --summary. MCP users can inspect recovery.reason and recovery.status in harness_factory_show.

## Check your result

The final test should save a bird twice and find one entry. Check the two commands, retained worker and combined diff. Your project should stay unchanged until you apply.

The video uses scripted workers and real tests in a temporary project. The walkthrough shows a direct Python import. A direct named import from a JavaScript module can identify the owner too. Wrappers and ambiguous ownership may prevent a match.
