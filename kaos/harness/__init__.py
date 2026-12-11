"""kaos.harness — the coding harness on top of the KAOS kernel.

Layers (see docs/harness.md):

- ``workspace``  a real, sandboxed, snapshot-able working directory
- ``tools``      coding tools (read/write/edit/glob/grep/bash) bound to it
- ``acp``        Agent Client Protocol client — bring your own agent
- ``session``    multi-turn session engine over a native or ACP backend
- ``bank``       MemRSI-style three-layer memory bank with provenance
- ``learning``   lessons proposed from an agent's own traces, gated and credited
- ``consensus``  second-opinion / race / converge across several agents
"""

from kaos.harness.workspace import Workspace, WorkspaceError, scope_key

__all__ = ["Workspace", "WorkspaceError", "scope_key"]
