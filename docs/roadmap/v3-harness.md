# v3 Roadmap — the harness

**Date:** 2026-12-07
**Branch:** `feat/harness`
**Supersedes:** the "do not build KAOS the coding agent" position in
[`v0.11-adoption.md`](v0.11-adoption.md). The rest of v0.11 stands.

## The decision

v0.11 said KAOS should be the flight recorder for agents people already run
and should not build its own coding agent. This roadmap keeps the first half
and changes the second: KAOS becomes a **harness around the agents people
already run**. The Agent Client Protocol makes that possible without
rebuilding a mature agent loop — Claude Code, Codex and others run as their
own processes with their own logins, and KAOS supplies what none of them
have: an audit trail in one file, learning that is visible and measured, and
consensus across agents.

Competitors compared: OpenHands and opencode. Neither learns from its own
runs, gates changes with an evaluation, or ships consensus. opencode has no
sandbox. OpenHands pins LiteLLM and so cannot be a KAOS dependency; it can
still be driven as an external ACP agent.

## What shipped on this branch

| Layer | Module | State |
| --- | --- | --- |
| Workspace: containment, sandboxed shell, snapshots/undo, worktrees | `kaos/harness/workspace.py` | built, tested; seatbelt verified on macOS, bwrap path untested on Linux |
| Coding tools: read / write / edit / glob / grep / bash | `kaos/harness/tools.py` | built, tested |
| ACP client (bring your own agent) | `kaos/harness/acp.py` | built; Claude and Codex verified live, Gemini handshake verified, others unexercised |
| Session engine: multi-turn, permissions, journal, resume | `kaos/harness/session.py` | built, tested, verified live |
| Memory bank (MemRSI structure, no training) | `kaos/harness/bank.py` | built, tested |
| Learning loop: reflection, pending → accepted, leave-one-out credit, curve | `kaos/harness/learning.py` | built, tested, verified live |
| Plasticity bridge: skills → session, outcomes → skill scores, dream → pending entries | `kaos/harness/plasticity.py` | built, tested; skill surfacing verified live with Claude |
| Autopilot: auto-verify, automatic adopt/retire, background credit | `kaos/harness/autopilot.py` | built, tested; background credit job not yet observed running detached |
| Desktop app: onboarding, chat, changes, learning | `kaos/ui/desk.py`, `kaos/ui/static/desk.html`, `kaos/desktop.py` | built, tested; verified on macOS with Claude and in a native window; Windows untested; no installer |
| Consensus: second opinion / race / converge, blind judge | `kaos/harness/consensus.py` | built, tested; race verified live (Claude vs Codex) |
| CLI: `up`, `chat`, `consensus`, `lessons`, `sessions`, `studio` | `kaos/cli/harness.py` | built |
| ACP server (`kaos acp`, editors connect to KAOS) | `kaos/harness/acp_server.py` | built; loopback-tested, not yet exercised from a real editor |
| RSI Studio | `kaos/ui/rsi.py`, `kaos/ui/static/rsi.html` | built, tested |
| Harbor / Terminal-Bench agent | `kaos/harness/harbor_agent.py` | built, tested; smoke task scored 1.0 through Harbor + Docker |
| Terminal-Bench probe (lock, gates, falsification) | `benchmarks/terminal_bench/` | registered; falsification self-test passes; **binding run not executed** |
| Schema v10 (additive) | `kaos/schema.py` | `harness_sessions`, `memory_bank`, `memory_bank_ops`, `consensus_runs` |

## What MemRSI contributed

Structure and credit, not training. The three-layer bank with validated
operations and provenance was MemRSI's largest single gain and needs no GPU.
Its replay-without-one-operation idea is the basis of leave-one-out credit.
Two of its negative results are design rules here: a self-improving loop must
not be able to edit its own evaluator or read path, and structural changes to
memory are not made mid-flight. Its SFT + GRPO memory manager is out of scope
(no fine-tuning).

## Gates — nothing below is claimed until its gate passes

| Gate | Claim it would license | State |
| --- | --- | --- |
| H1 | "The learned library raises the harness pass rate on held-out Terminal-Bench tasks" | probe registered (`benchmarks/terminal_bench`, lock `98cf116f…`); not run |
| H2 | "Consensus beats the best single agent at equal total usage, and beats two samples of the best agent" | **no probe written yet** |
| H3 | "A lesson with positive leave-one-out credit keeps its sign on a second task" | **no probe written yet** |
| H5 | "Showing matching library skills to a session raises its pass rate" | **no probe written yet** |
| H6 | "Choosing memory for the task (`select_memory`) does at least as well as sending the whole bank, at lower token cost" | **no probe written yet** |
| H4 | A listed Terminal-Bench entry with three rows: learning off, frozen library, consensus | blocked on H1 |

REJECT and VOID are publishable outcomes. No retune-and-rerun.

## Known gaps

1. **No measured benchmark score.** The harness has run one smoke task under
   Harbor. Nothing about leaderboard position is known.
2. **Learning is unproven.** The mechanism works end to end; whether it helps
   is exactly what H1 and H3 test. The only live credit measurement so far was
   a null (0.0) on a trivial task.
3. **ACP agents run their own tools.** With a vendor agent, file edits and
   commands happen in the vendor process. KAOS journals them and can wrap the
   whole process in its sandbox (`--sandbox-agent`). That mode is verified
   with Claude on macOS (one full session: edit, test, verify, undo) and
   untested with other agents and on Linux. It is opt-in, not the default.
4. **`kaos acp` is untested in a real editor.** It passes a loopback test
   (ACP client ⇄ KAOS ⇄ scripted agent); reflection only runs if the editor
   closes the connection cleanly.
5. **The native loop's subscription providers are still lossy** (`claude_code`,
   `agent_sdk`, the Codex plugin flatten each turn). API-key and local-model
   providers are the intended native route; ACP is the subscription route.
6. **Consensus win rates are recorded but not yet used for routing.**
7. **Scored Terminal-Bench runs need model usage** on the order of
   tasks × 5 samples × 2 arms, plus the development pass.

## Next, in order

1. Build the development library and run H1. Log the verdict whatever it is.
2. Write and register the H2 consensus probe before using consensus in any claim.
3. Exercise `kaos acp` from Zed and one other editor.
4. Exercise `--sandbox-agent` with every agent and the Linux `bwrap` path in CI; then decide whether it becomes the default.
5. Use recorded win rates to pick the agent for a task class.
