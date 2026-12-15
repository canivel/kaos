"""Session-only device proof and the local Desk account boundary."""

from __future__ import annotations

import os
import re
import sys
from pathlib import Path

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, utils


def owner(store, session):
    # The desktop is local. Neither an SSH login name nor a provider account
    # identifies the owner of a Desk. Bind the session to the app and its DB.
    uid = os.geteuid() if hasattr(os, "geteuid") else None
    if sys.platform == "darwin" and Path("/dev/console").stat().st_uid != uid:
        raise ValueError("Pair from the active desktop account.")
    path = getattr(store, "db_path", ":memory:")
    file = None
    if path != ":memory:":
        info = Path(path).stat()
        file = info.st_dev, info.st_ino, info.st_uid
    return uid, id(store), file, os.environ.get("KAOS_HOME"), session()


def public_key(value):
    if not isinstance(value, str) or not re.fullmatch("04[0-9a-f]{128}", value):
        raise ValueError("Invalid public key")
    return ec.EllipticCurvePublicKey.from_encoded_point(ec.SECP256R1(), bytes.fromhex(value))


def verify(peer, signature, body, sequence):
    if (
        type(sequence) is not int
        or not peer["sequence"] < sequence <= 2**53 - 1
        or not isinstance(signature, str)
        or not re.fullmatch("[0-9a-f]{128}", signature)
    ):
        raise ValueError("Invalid request")
    # Browser Web Crypto uses fixed-width IEEE P1363 signatures. The Python
    # verifier expects a DER signature and verifies the exact UTF-8 body.
    der = utils.encode_dss_signature(int(signature[:64], 16), int(signature[64:], 16))
    try:
        peer["public"].verify(der, body, ec.ECDSA(hashes.SHA256()))
    except InvalidSignature as exc:
        raise ValueError("Invalid request") from exc
    peer["sequence"] = sequence
