"""Encrypted recovery checkpoint for the trusted, offline runner pilot.

The host supplies a separate database, a per-project secret and the digest of
the last accepted checkpoint. Never obtain these from a runner or an archive.
"""

from __future__ import annotations

from contextlib import contextmanager
import json
import os
from pathlib import Path
import sqlite3

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from kaos.harness.runner_store import _digest, _hash, _scope_hash


class Checkpoints:
    """One encrypted current copy per project. No enrollment or network access."""

    def __init__(self, path):
        self.path = Path(path)
        with self._db() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS checkpoints(
                scope TEXT PRIMARY KEY, digest TEXT, body BLOB,
                CHECK ((digest IS NULL) = (body IS NULL)))""")

    @contextmanager
    def _db(self, live=None):
        db = sqlite3.connect(self.path, timeout=8)
        try:
            with db:
                db.execute("PRAGMA secure_delete=ON")
                if live is not None:
                    db.execute("ATTACH DATABASE ? AS live", (str(live.resolve(strict=True)),))
                    for schema in ("main", "live"):
                        mode = db.execute(f"PRAGMA {schema}.journal_mode").fetchone()[0]
                        if mode not in {"delete", "truncate", "persist"}:
                            raise ValueError(
                                "Coordinated changes require files with rollback journals."
                            )
                        db.execute(f"PRAGMA {schema}.secure_delete=ON")
                        db.execute(f"PRAGMA {schema}.synchronous=FULL")
                db.execute("BEGIN IMMEDIATE")
                yield db
        finally:
            db.close()

    @staticmethod
    def _cipher(key):
        if not isinstance(key, bytes) or len(key) != 32:
            raise ValueError("Supply the project's 32-byte recovery key.")
        return AESGCM(key)

    @staticmethod
    def _context(scope, digest):
        return f"Kaos/runner-checkpoint/v1/{scope}/{digest}".encode()

    def _load(self, db, scope, key, expected):
        _digest(expected)
        row = db.execute("SELECT digest, body FROM checkpoints WHERE scope=?", (scope,)).fetchone()
        if not row or row[0] != expected:
            raise ValueError("No current checkpoint matches the supplied digest.")
        blob = row[1]
        try:
            raw = self._cipher(key).decrypt(blob[:12], blob[12:], self._context(scope, expected))
        except (InvalidTag, TypeError, ValueError):
            raise ValueError("Cannot verify the checkpoint.") from None
        if _hash(raw) != expected:
            raise ValueError("Checkpoint content mismatch.")
        return raw

    def _separate(self, host):
        if self.path.samefile(host.path):
            raise ValueError("Use a separate checkpoint database.")

    def save(self, project, key, *, previous):
        """Require a current administrator and the prior digest for replacement."""
        self._separate(project.host)
        scope = _scope_hash(*project.scope)
        cipher = self._cipher(key)
        with self._db() as db:
            if previous is None:
                if db.execute("SELECT 1 FROM checkpoints WHERE scope=?", (scope,)).fetchone():
                    raise ValueError("This checkpoint already exists or was retired.")
                old = []
            else:
                old = json.loads(self._load(db, scope, key, previous))["project"]["events"]
            raw, digest = project.backup()
            events = json.loads(raw)["project"]["events"]
            if events[: len(old)] != old:
                raise ValueError("The project history diverged from its last checkpoint.")
            nonce = os.urandom(12)
            body = nonce + cipher.encrypt(nonce, raw, self._context(scope, digest))
            db.execute("INSERT OR REPLACE INTO checkpoints VALUES(?,?,?)", (scope, digest, body))
            return digest

    def rotate(self, project, key, replacement, *, expected):
        """Re-encrypt a reviewed checkpoint and record the change atomically."""
        self._separate(project.host)
        cipher = self._cipher(replacement)
        if replacement == key:
            raise ValueError("Choose a new checkpoint key.")
        scope = _scope_hash(*project.scope)
        with self._db(project.host.path) as db:
            self._load(db, scope, key, expected)
            raw, digest = project._rotate_checkpoint(db, expected)
            nonce = os.urandom(12)
            body = nonce + cipher.encrypt(nonce, raw, self._context(scope, digest))
            changed = db.execute(
                "UPDATE checkpoints SET digest=?, body=? WHERE scope=? AND digest=?",
                (digest, body, scope, expected),
            )
            if changed.rowcount != 1:
                raise ValueError("Checkpoint could not be replaced.")
            return digest

    def audit(self, org, project, key, *, expected):
        """Return only the event history for a host holding the external key and digest."""
        with self._db() as db:
            raw = self._load(db, _scope_hash(org, project), key, expected)
            return json.loads(raw)["project"]["events"]

    def restore(self, host, org, project, owner, key, *, expected):
        """Use only after fencing the previous host and checking for outstanding work."""
        self._separate(host)
        with self._db() as db:
            raw = self._load(db, _scope_hash(org, project), key, expected)
            host.recover(org, project, owner, raw, expected=expected)

    def retire(self, project, key, *, expected):
        """Delete both local copies in one SQLite transaction after an admin review."""
        self._separate(project.host)
        scope = _scope_hash(*project.scope)
        with self._db(project.host.path) as db:
            self._load(db, scope, key, expected)
            project._retire(db, expected, attached=True)
            db.execute("UPDATE checkpoints SET digest=NULL,body=NULL WHERE scope=?", (scope,))
