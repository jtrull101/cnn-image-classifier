"""Throwaway signing keys and tokens that stand in for Keycloak in unit tests."""

import json
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import jwt
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.x509.oid import NameOID
from jwt import PyJWKClient
from jwt.algorithms import RSAAlgorithm

ISSUER = "https://keycloak.test/realms/test"
AUDIENCE = "cnn-image-classifier"
USER_ROLE = "classifier-user"
CREATOR_ROLE = "classifier-creator"
KEY_ID = "test-key"
_LIFETIME_SECONDS = 300


@dataclass(frozen=True)
class Signer:
    """An RSA key pair that signs tokens and publishes its public half as a JWKS."""

    private_key: rsa.RSAPrivateKey
    name: str

    @classmethod
    def generate(cls) -> "Signer":
        """Create a signer with a fresh key."""
        key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        return cls(key, uuid.uuid4().hex)

    def trust(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Turn authentication on with this signer's keys in place of Keycloak's.

        Each signer gets its own key URL, because the API caches keys per URL.
        """
        monkeypatch.delenv("IMG_CLASSIFIER_AUTH_DISABLED", raising=False)
        monkeypatch.setenv("IMG_CLASSIFIER_OIDC_ISSUER_URL", ISSUER)
        monkeypatch.setenv("IMG_CLASSIFIER_OIDC_JWKS_URL", f"https://keycloak.test/{self.name}")
        monkeypatch.setattr(PyJWKClient, "fetch_data", lambda client: self.jwks())

    def jwks(self, algorithm: str = "RS256") -> dict[str, Any]:
        """The key set a Keycloak certificate endpoint would return."""
        key = json.loads(RSAAlgorithm.to_jwk(self.private_key.public_key()))
        return {"keys": [{**key, "kid": KEY_ID, "use": "sig", "alg": algorithm}]}

    def token(self, *roles: str, algorithm: str = "RS256", **overrides: Any) -> str:
        """A valid access token with ``roles``; ``overrides`` replace or (None) drop claims."""
        now = int(time.time())
        claims: dict[str, Any] = {
            "iss": ISSUER,
            "aud": AUDIENCE,
            "sub": "someone",
            "iat": now,
            "exp": now + _LIFETIME_SECONDS,
            "roles": list(roles),
            **overrides,
        }
        present = {name: value for name, value in claims.items() if value is not None}
        return jwt.encode(present, self.private_key, algorithm=algorithm, headers={"kid": KEY_ID})


def write_ca(directory: Path, name: str) -> Path:
    """Write a throwaway self-signed CA certificate called ``name``."""
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    now = datetime.now(UTC)
    certificate = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(now - timedelta(minutes=1))
        .not_valid_after(now + timedelta(days=1))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .sign(key, hashes.SHA256())
    )
    path = directory / "ca.crt"
    path.write_bytes(certificate.public_bytes(serialization.Encoding.PEM))
    return path
