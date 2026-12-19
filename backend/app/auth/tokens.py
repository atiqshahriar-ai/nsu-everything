from threading import Lock
from uuid import UUID

import jwt
from fastapi import Request
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer

from app.core.config import Settings
from app.core.errors import Problem

bearer = HTTPBearer(auto_error=False)
DEMO_USERS = {
    "demo-alice": UUID("10000000-0000-4000-8000-000000000001"),
    "demo-bob": UUID("10000000-0000-4000-8000-000000000002"),
}


class TokenVerifier:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.issuer = settings.supabase_url.rstrip("/") + "/auth/v1" if settings.supabase_url else None
        self.keys = (
            jwt.PyJWKClient(self.issuer + "/.well-known/jwks.json", timeout=4, lifespan=300)
            if self.issuer
            else None
        )
        self._keys_lock = Lock()
        self._last_refresh = 0.0
        self._cached_keys = {}

    def verify(self, token: str) -> UUID:
        if self.settings.demo_auth and token in DEMO_USERS:
            return DEMO_USERS[token]
        if not self.issuer or len(token) > 8192:
            raise Problem(401, "invalid_token")
        try:
            header = jwt.get_unverified_header(token)
            algorithm = header.get("alg")
            if algorithm == "HS256" and self.settings.supabase_jwt_secret:
                key = self.settings.supabase_jwt_secret.get_secret_value()
            elif algorithm in {"ES256", "RS256"}:
                key = self._public_key(header.get("kid"), algorithm)
            else:
                raise ValueError
            claims = jwt.decode(
                token,
                key,
                algorithms=[algorithm],
                audience="authenticated",
                issuer=self.issuer,
                options={"require": ["exp", "iat", "sub", "aud", "iss"]},
            )
            if claims.get("role") != "authenticated" or claims.get("is_anonymous"):
                raise ValueError
            return UUID(claims["sub"])
        except (jwt.PyJWTError, ValueError, TypeError, AttributeError):
            raise Problem(401, "invalid_token") from None

    def _public_key(self, kid: str, algorithm: str):
        from time import monotonic

        if not isinstance(kid, str) or not 1 <= len(kid) <= 128:
            raise ValueError
        with self._keys_lock:
            age = monotonic() - self._last_refresh
            if age >= 300 or (kid not in self._cached_keys and age >= 10) or not self._last_refresh:
                self._last_refresh = monotonic()
                self._cached_keys = {}
                self._cached_keys = {key.key_id: key for key in self.keys.get_signing_keys(refresh=True)}
            key = self._cached_keys.get(kid)
            if key is None or key.algorithm_name != algorithm:
                raise ValueError
            return key.key


def verify_bearer(request: Request, credentials: HTTPAuthorizationCredentials | None) -> UUID:
    if credentials is None:
        raise Problem(401, "authentication_required")
    return request.app.state.auth.verify(credentials.credentials)
