# Twelve-project comparison plan

December 13, 2026. We fixed the prompts, regressions, independent probes and scoring rule before the first model run. See [extended.py](extended.py) and [trial.py](trial.py).

- Each harness gets all 12 new projects, one initial correction and two follow-ups per project. Every request starts a fresh session. Each project and harness has separate state.
- Compare Kaos 3.4.1 with Codex CLI on GPT-6.1 Terra, Claude Code on Sonnet 5.5, and OpenHands SDK and OpenCode on local Qwen3.8 27B MLX 4-bit. Use the same fixtures for all seven configurations. Local runs share the hardware, with thinking disabled.
- Apply a 300-second limit per request. Count timeouts as misses and continue the remaining phases. Log any infrastructure failures separately. Never substitute an older result or repeat a completed task to improve its score.
- The first score is the percentage of initial corrections that pass. The main retention score is the percentage of 24 follow-ups that restore the original intended behavior. Include both follow-ups even if the initial fix failed. Break out the 12 older-branch refactors and the 12 refactors with any added tests retained. A pass requires normal completion, passing project tests and the independent probe.
- The follow-ups share the same 12 bugs. One run per setup cannot establish a general ranking. Compare within a model. No timing or cost claim comes from these sessions.
