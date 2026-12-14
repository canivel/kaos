[Tutorials](README.md) / Desktop

# Set up your first project

Start with a project you can change safely. A small request in a disposable folder lets you check the model, permissions and test runner before you open a working repository.

[![Set up your first project](../../website/assets/tutorials/install.webp)](https://www.kaosharness.com/learn/install)

**[Watch the narrated tutorial (0:33)](https://youtu.be/-pLA_oJlpKA?t=0)** · [Read online](https://www.kaosharness.com/guides/install) · [Reference guide](https://github.com/canivel/kaos/blob/main/docs/app.md) · [Example files](https://github.com/canivel/kaos/tree/main/examples/festival) · [Download Kaos](https://www.kaosharness.com/download)

## Before you start

Use a trusted project folder. The Festival example in the Kaos repository works for this walkthrough.

## 1. Install and open Kaos

Choose the installer for your computer. On a Mac, check About This Mac before choosing Apple silicon or Intel.

On macOS drag Kaos from the disk image into Applications. Windows users can run the experimental unsigned installer. On Linux make the downloaded binary executable and run it with the app argument. Python users can run kaos app.

## 2. Connect a model

Sign in to an agent on this computer, then select it in Settings. Choose the built-in agent to use Kaos tools.

You can use a configured model or an installed coding agent. For a terminal install, run kaos setup in a new folder and check the result with kaos up.

## 3. Set limits

Start with Ask so you can review edits. Set a conversation budget and choose how much control you want over learning.

Select Ask me first to review proposed checks. Check your available sandbox with kaos doctor before asking an agent to run tests.

## 4. Choose a folder

Select Choose folder and ask which tests cover ticket scans. Confirm the project path before you send the question.

Try “Which tests exercise admissions.py? Explain missing cases without editing files.” Check any file names in the reply against the files in your folder.

## Check your result

You can select an available model and ask about the selected project. If setup lists a missing agent, complete its sign-in and reopen Kaos.

If the agent can answer a question but cannot make a change, check the selected permission mode and project path separately.
