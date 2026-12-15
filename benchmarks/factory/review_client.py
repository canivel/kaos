"""A Python counterpart to the Web Crypto viewer for local benchmark/test fixtures."""

import json

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils


class Device:
    def __init__(self):
        self.key = ec.generate_private_key(ec.SECP256R1())
        self.sequence = 0
        self.public = (
            self.key.public_key()
            .public_bytes(serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint)
            .hex()
        )

    def sign(self, payload):
        self.sequence += 1
        body = json.dumps(dict(payload, sequence=self.sequence), separators=(",", ":")).encode()
        r, s = utils.decode_dss_signature(self.key.sign(body, ec.ECDSA(hashes.SHA256())))
        return f"{r:064x}{s:064x}", body

    async def send(self, client, payload, origin=None):
        signature, body = self.sign(payload)
        headers = {"Authorization": "Device " + signature, "Content-Type": "application/json"}
        if origin:
            headers["Origin"] = origin
        return await client.post("/v1/build", headers=headers, content=body)
