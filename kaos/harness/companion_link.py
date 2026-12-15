"""Use an existing trusted OpenSSH account to reach a loopback-only Kaos host."""

import re
import shutil
import subprocess


def arguments(destination, port, *, local=48731):
    if not re.fullmatch(
        r"(?:[a-zA-Z0-9_][a-zA-Z0-9_.-]{0,63}@)?[a-zA-Z0-9][a-zA-Z0-9.-]{0,252}", destination
    ):
        raise ValueError("Specify a trusted SSH host name or user@host.")
    if any(type(n) is not int or not 1024 <= n <= 65535 for n in (port, local)):
        raise ValueError("Choose a companion port from 1024 to 65535.")
    return [
        "-N",
        "-T",
        "-a",
        "-x",
        "-F",
        "none",
        "-o",
        "BatchMode=yes",
        "-o",
        "StrictHostKeyChecking=yes",
        "-o",
        "UpdateHostKeys=no",
        "-o",
        "ExitOnForwardFailure=yes",
        "-o",
        "ServerAliveInterval=15",
        "-o",
        "ServerAliveCountMax=3",
        "-L",
        f"127.0.0.1:{local}:127.0.0.1:{port}",
        destination,
    ]


def link(destination, port):
    ssh = shutil.which("ssh")
    if not ssh:
        raise ValueError("Install OpenSSH to connect to a trusted host.")
    if subprocess.run([ssh, *arguments(destination, port)]).returncode:
        raise ValueError("Connection ended. Check the host key, your SSH agent and the local port.")


AUDIT = "factory.companion.v1"


def history(afs, rid):
    return [
        {"action": row["payload"]["action"], "at": row["payload"]["at"]}
        for row in afs.events.get_events(rid, event_type=AUDIT, limit=100)
    ]
