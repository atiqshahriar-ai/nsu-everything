from datetime import UTC, datetime, timedelta
from uuid import uuid4

import jwt
import pytest
from app.auth.tokens import TokenVerifier
from app.core.config import Settings
from app.core.errors import Problem
from cryptography.hazmat.primitives.asymmetric import ec
from pydantic import ValidationError


def test_asymmetric_supabase_signature_claims_and_key_selection(monkeypatch):
    private = ec.generate_private_key(ec.SECP256R1())
    key = jwt.PyJWK.from_json(jwt.algorithms.ECAlgorithm.to_jwk(private.public_key()), algorithm="ES256")
    key._jwk_data["kid"] = "test-key"
    auth = TokenVerifier(Settings(_env_file=None, supabase_url="https://project.example"))
    monkeypatch.setattr(auth.keys, "get_signing_keys", lambda **_: [key])
    subject = uuid4()
    now = datetime.now(UTC)
    claims = dict(
        aud="authenticated",
        role="authenticated",
        sub=str(subject),
        iat=now,
        exp=now + timedelta(seconds=60),
        iss="https://project.example/auth/v1",
    )

    def signed(overrides, signing_key=private):
        return jwt.encode(
            {**claims, **overrides}, signing_key, algorithm="ES256", headers={"kid": "test-key"}
        )

    assert auth.verify(signed({})) == subject
    for overrides in (
        {"iss": "https://other.example/auth/v1"},
        {"role": "service_role"},
        {"aud": "wrong"},
        {"exp": now - timedelta(seconds=5)},
        {"sub": "bad"},
        {"is_anonymous": True},
    ):
        with pytest.raises(Problem, match="invalid_token"):
            auth.verify(signed(overrides))
    with pytest.raises(Problem, match="invalid_token"):
        auth.verify(signed({}, ec.generate_private_key(ec.SECP256R1())))


def test_production_forbids_development_identity_and_ai():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production", demo_auth=True)
    with pytest.raises(ValidationError):
        Settings(_env_file=None, environment="production", ai_provider="synthetic")


def test_rejects_non_https_canvas_origin_and_shared_google_grant():
    with pytest.raises(ValidationError):
        Settings(_env_file=None, canvas_base_url="http://127.0.0.1")
    with pytest.raises(ValidationError):
        Settings(_env_file=None, gmail_client_id="same", classroom_client_id="same")
