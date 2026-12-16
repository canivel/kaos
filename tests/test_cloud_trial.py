import base64
import stat
import time

from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec, utils
import pytest

from mobile.cloud_trial import CloudBridge, create_key, ticket


def test_owner_keeps_signing_key(tmp_path):
    file = tmp_path / "issuer.pem"
    value = create_key(file)
    assert stat.S_IMODE(file.stat().st_mode) == 0o600
    with pytest.raises(FileExistsError):
        create_key(file)
    public = ec.EllipticCurvePublicKey.from_encoded_point(
        ec.SECP256R1(), base64.urlsafe_b64decode(value + "=")
    )
    private = serialization.load_pem_private_key(file.read_bytes(), password=None)
    expires = int(time.time()) + 100
    host = ticket(private, "1" * 32, "host", expires)
    phone = ticket(private, "1" * 32, "phone", expires)
    assert host != phone
    for grant in [host, phone]:
        message, signature = grant.rsplit(".", 1)
        raw = base64.urlsafe_b64decode(signature + "==")
        r, s = int.from_bytes(raw[:32], "big"), int.from_bytes(raw[32:], "big")
        public.verify(utils.encode_dss_signature(r, s), message.encode(), ec.ECDSA(hashes.SHA256()))


@pytest.mark.parametrize(
    "url",
    [
        "ws://example.org/v1/link",
        "wss://example.org/v1/link",
        "wss://x.y.workers.dev/foo",
        "wss://x.y.workers.dev/v1/link?key=value",
        "ws://0.0.0.0:1234/v1/link",
    ],
)
def test_restrict_endpoint(url):
    with pytest.raises(ValueError):
        CloudBridge(None, url, None)
