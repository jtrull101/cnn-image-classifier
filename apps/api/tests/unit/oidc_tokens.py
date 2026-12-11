"""Throwaway signing keys and tokens that stand in for Keycloak in unit tests."""

import json
import time
from dataclasses import dataclass
from typing import Any

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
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

    @classmethod
    def generate(cls) -> "Signer":
        """Create a signer with a fresh key."""
        return cls(rsa.generate_private_key(public_exponent=65537, key_size=2048))

    def trust(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """Turn authentication on with this signer's keys in place of Keycloak's.

        Each signer gets its own key URL, because the API caches keys per URL.
        """
        monkeypatch.delenv("IMG_CLASSIFIER_AUTH_DISABLED", raising=False)
        monkeypatch.setenv("IMG_CLASSIFIER_OIDC_ISSUER_URL", ISSUER)
        monkeypatch.setenv("IMG_CLASSIFIER_OIDC_JWKS_URL", f"https://keycloak.test/{id(self)}")
        monkeypatch.setattr(PyJWKClient, "fetch_data", lambda client: self.jwks())

    def jwks(self) -> dict[str, Any]:
        """The key set a Keycloak certificate endpoint would return."""
        key = json.loads(RSAAlgorithm.to_jwk(self.private_key.public_key()))
        return {"keys": [{**key, "kid": KEY_ID, "use": "sig", "alg": "RS256"}]}

    def token(self, *roles: str, **overrides: Any) -> str:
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
        return jwt.encode(present, self.private_key, algorithm="RS256", headers={"kid": KEY_ID})
