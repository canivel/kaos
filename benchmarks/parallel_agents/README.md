# Parallel coding comparison

The fixtures exercise independent changes in a small JavaScript project. They measure whether three concurrent workers can produce one working result. They do not measure long-term learning or general coding quality.

## Protocol

Use the same machine, subscription models and fresh copies of both projects. Start a new conversation for each task. Disable prior project memory. Request GPT-6.1 Terra as lead and first worker, Claude Sonnet 5.5 second and GPT-6.1 Terra third. Use the prompt printed by the generator. Give each app 300 seconds from submission through the combined test. Count planning and repairs. Record pauses, requested and reported models and overlapping worker times. Verify the original smoke test is unchanged and only the three assigned files changed. Score the four hidden assertions per module from outside the checkout.

Run each task twice per app. A completed task requires the project test, 12 hidden checks, correct file scope and three overlapping assignments. Compare full completions first. On a tie require all four passes per app, a lower median wall time by at least 10% and no slower task median. Unavailable providers, unmatched models or missing runs prevent a release decision. Report the individual runs. This small sample cannot establish a general speed advantage.

## Reproduce

From this directory, choose a new folder for every run. Repeat with calendar in place of incidents.

```sh
python fixture.py create incidents /tmp/incidents-run-1
# Open the new folder in the harness and submit the printed request.
git -C /tmp/incidents-run-1 status --short
(cd /tmp/incidents-run-1 && node --test)
python fixture.py score incidents /tmp/incidents-run-1
```

The smoke test uses one public example per module. Hidden cases include invalid latency samples, duplicate service names, email punctuation, Unicode initials and overbooked rooms. Each hidden check also compares the input before and after the function call.

To run the KAOS side from a source installation, use the following command in this folder. It uses your provider quota and allows automatic editing and shell commands inside a new sample project. A fresh KAOS home isolates settings, the database and logs. The script refuses an existing output directory.

```sh
python run_kaos.py incidents /tmp/kaos-incidents-1 codex:gpt-6.1-terra claude:claude-sonnet-5-5 codex:gpt-6.1-terra
```

Inspect the timeline for the actual workers, models, overlap and final check status. The KAOS database and generated changes stay in the output folder.
