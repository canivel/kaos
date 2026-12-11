"""Agent isolation — logical (SQL-scoped) isolation of each agent's filesystem.

This is the only isolation tier KAOS ships. A FUSE/namespace tier used to be
described here and in the docs, but the module it needed was never written,
so it could not run; it has been removed rather than left as a claim. For
OS-level confinement of the *commands* an agent runs, see the sandboxed shell
in ``kaos.harness.workspace`` (``sandbox-exec`` on macOS, ``bwrap`` on Linux).
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from kaos.core import Kaos


@dataclass
class IsolationConfig:
    """Configuration for agent isolation."""

    mode: str = "logical"  # the only supported mode


class LogicalIsolation:
    """
    Logical isolation via SQL scoping.

    Every VFS operation is scoped by agent_id, so code holding this object
    can only reach one agent's files and state. It is a scoping convenience,
    not a security boundary against code with access to the database file.
    """

    def __init__(self, afs: Kaos, agent_id: str):
        self.afs = afs
        self.agent_id = agent_id

    def read(self, path: str) -> bytes:
        return self.afs.read(self.agent_id, path)

    def write(self, path: str, content: bytes) -> None:
        self.afs.write(self.agent_id, path, content)

    def delete(self, path: str) -> None:
        self.afs.delete(self.agent_id, path)

    def ls(self, path: str = "/") -> list[dict]:
        return self.afs.ls(self.agent_id, path)

    def exists(self, path: str) -> bool:
        return self.afs.exists(self.agent_id, path)

    def mkdir(self, path: str) -> None:
        self.afs.mkdir(self.agent_id, path)

    def get_state(self, key: str):
        return self.afs.get_state(self.agent_id, key)

    def set_state(self, key: str, value) -> None:
        self.afs.set_state(self.agent_id, key, value)


def create_isolation(
    afs: Kaos, agent_id: str, config: IsolationConfig | None = None
) -> LogicalIsolation:
    """Factory to create the isolation wrapper for an agent."""
    config = config or IsolationConfig()
    if config.mode == "logical":
        return LogicalIsolation(afs, agent_id)
    if config.mode in ("fuse", "namespace"):
        raise ValueError(
            f"Isolation mode '{config.mode}' is not available: KAOS ships only "
            "'logical' isolation. Set isolation.mode: logical in kaos.yaml."
        )
    raise ValueError(f"Unknown isolation mode: {config.mode}")
