# KAOS documentation

KAOS is a lean coding harness that learns rules: a desktop app, a terminal
client and an editor backend around the AI agent you already have, built on a
runtime that keeps every agent's files, actions and memory in one SQLite file.

## Start here

| | |
| --- | --- |
| [The app](app.md) | install, first run, a conversation, costs and limits, teams |
| [What KAOS is built on](concepts.md) | lean harness, rules not notes, your own agent, everything on record; the papers and what our tests said |
| [The harness](harness.md) | the full reference: agents and models, sessions, commands, budgets, permissions, hooks, learning, connectors, consensus, teams, editors, Windows, what is not built yet |

```bash
pip install 'kaos-harness[desktop]'
kaos doctor fix      # checks this computer, installs what is missing after asking
kaos app             # or: cd your-repo && kaos chat
```

## Reference

| | |
| --- | --- |
| [CLI reference](cli-reference.md) | every command and flag |
| [MCP](mcp-integration.md) | KAOS as an MCP server (all 68 MCP tools), and MCP servers as connectors for the agent |
| [Schema](schema.md) | all 30 SQLite tables, columns and indexes |
| [Architecture](architecture.md) | internal subsystems, data flow, design decisions |
| [Deployment](deployment.md) | local models with vLLM, production config, Docker |
| [Installers](../packaging/README.md) | how the .dmg, the Windows Setup and the Linux file are built, and what is verified |

## How we test our own claims

| | |
| --- | --- |
| [Falsifiable eval](falsifiable-eval.md) | a mechanism must pass a registered, hash-locked test it could fail before it ships |
| [Development comparisons](../benchmarks/terminal_bench/dev/README.md) | every registered comparison of the benchmark agent with its results, lost ones included |
| [Philosophy](philosophy.md) | why KAOS integrates research in place of inventing, and the criteria |

## The runtime

| | |
| --- | --- |
| [Checkpoints](checkpoints.md) | snapshot, restore, diff, automatic checkpoints |
| [Cross-agent memory](memory.md) | searchable memory across agents and sessions |
| [Skill library](skills.md) | procedural skill templates with usage tracking |
| [Neuroplasticity](neuroplasticity.md) | how the library ranks and prunes itself with use |
| [Shared log](shared-log.md) | the intent, vote, decide protocol for coordination |
| [Dashboard](dashboard.md) | Gantt timeline, agent inspector, live events |
| [Meta-Harness](meta-harness.md) | automated search over prompts and strategies |
| [Use cases](use-cases.md) | code review swarm, parallel refactor, post-mortem, incident response |

## Tutorials

| | |
| --- | --- |
| [Local agents](tutorial-local-agents.md) | fully autonomous agents on a local vLLM |
| [Autoresearch](tutorial-autoresearch.md) | parallel hypothesis agents, results compared in SQL |

## Words used throughout

**Harness.** The program around a model: workspace, tools, limits, memory.

**Lesson.** One short rule learned from a conversation, with its source. A
conversation is handed six at most.

**Credit.** What a lesson is worth: the same task replayed with and without
it.

**Journal.** The append-only record of every model call, tool call and state
change, in the `events` table.

**Checkpoint.** A snapshot of an agent's files and state. Restoring one is
how a turn is undone.

**Connector.** An MCP server the agent may use, started only after you
approved it.

**Single `.db` file.** The whole runtime is one SQLite file. Copy it to back
it up, open it in any SQLite client.

Examples are in [`examples/`](../examples/).
