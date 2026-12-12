# Credits and citations

[Documentation](README.md) · [Source](../README.md)

## Credits

KAOS builds on ideas from several open-source projects and research papers:

**Cross-Agent Memory** (`kaos/memory.py`, `kaos memory` CLI, `agent_memory_*` MCP tools)
Inspired by [claude-mem](https://github.com/thedotmack/claude-mem) by Alex Newman ([@thedotmack](https://github.com/thedotmack)), AGPL-3.0.
The core idea — agents writing compact, searchable memories for cross-session retrieval — is taken directly from claude-mem. KAOS adapts it for SQLite FTS5, multi-agent access, and typed entries.

**Shared Log / LogAct Protocol** (`kaos/shared_log.py`, `kaos log` CLI, `shared_log_*` MCP tools)
Inspired by **LogAct: Enabling Agentic Reliability via Shared Logs**
Balakrishnan, Shi, Lu, Goel, Baral, Lyu, Dredze (2026), Meta. [arXiv:2604.07988](https://arxiv.org/abs/2604.07988)
The intent/vote/decision 4-stage loop and append-only log design are taken directly from LogAct. KAOS adapts it for SQLite WAL mode, adds `policy` and `mail` entry types, and integrates agent_id as a first-class citizen.

**CORAL** (stagnation detection, skill distillation, co-evolution)
Meta-Harness's CORAL features are independently derived from similar ideas in the evolutionary optimization literature.

**Skill Library** (`kaos/skills.py`, `kaos skills` CLI, `skill_*` MCP tools)
Informed by **Externalization in LLM Agents: A Unified Review of Memory, Skills, Protocols and Harness Engineering**
Zhou, Chai, Chen, et al. (2026). [arXiv:2604.08224](https://arxiv.org/abs/2604.08224)
The paper's skills axis — parameterized procedural templates that agents save, search, and apply — is the foundation for KAOS's SkillStore. KAOS adapts it for SQLite FTS5, adds usage/success tracking for reliability ranking, and integrates it alongside memory and shared log as the third externalization layer.

**EvoSkills / MemPalace**
Earlier KAOS versions integrated ideas from EvoSkills (v0.5.1) and MemPalace (v0.5.2).

---

## Cite

Two companion preprints — **the machine** (architecture + discipline) and **the field report** (what the discipline caught):

> Canivel, D. (2026). *Benchmark Gifts: Four Measurable Workload Properties That Decided Agent-Mechanism Transfer in a Local-First Harness.* Zenodo. [doi:10.5281/zenodo.21688617](https://doi.org/10.5281/zenodo.21688617)

```bibtex
@misc{canivel2026gifts,
  author       = {Canivel, Danilo},
  title        = {Benchmark Gifts: Four Measurable Workload Properties That Decided Agent-Mechanism Transfer in a Local-First Harness},
  year         = {2026},
  publisher    = {Zenodo},
  doi          = {10.5281/zenodo.21688617},
  url          = {https://doi.org/10.5281/zenodo.21688617}
}
```

The preprint on KAOS's plasticity architecture and falsifiable-eval discipline:

> Canivel, D. (2026). *Plasticity Without Parameters: Two-Timescale Usage-Statistics Consolidation in a Local-First Agent Harness.* Zenodo. [doi:10.5281/zenodo.21533588](https://doi.org/10.5281/zenodo.21533588)

```bibtex
@misc{canivel2026plasticity,
  author       = {Canivel, Danilo},
  title        = {Plasticity Without Parameters: Two-Timescale Usage-Statistics Consolidation in a Local-First Agent Harness},
  year         = {2026},
  publisher    = {Zenodo},
  doi          = {10.5281/zenodo.21533588},
  url          = {https://doi.org/10.5281/zenodo.21533588}
}
```

---

KAOS is open source, MIT licensed. Contributions welcome.
