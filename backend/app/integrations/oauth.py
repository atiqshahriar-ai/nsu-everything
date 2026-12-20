import base64
import hashlib
from datetime import UTC, datetime
from secrets import token_urlsafe
from typing import Literal
from urllib.parse import urlencode

from pydantic import Field

from app.core.errors import Problem
from app.core.models import Model
from app.integrations.base import Client
from app.integrations.service import connect

GOOGLE_TOKEN_ORIGIN = "https://oauth2.googleapis.com"
GOOGLE_AUTH = "https://accounts.google.com/o/oauth2/v2/auth"
SCOPES = {
    "gmail": ("https://www.googleapis.com/auth/gmail.readonly",),
    "classroom": tuple(
        "https://www.googleapis.com/auth/classroom." + name
        for name in (
            "courses.readonly",
            "announcements.readonly",
            "coursework.me.readonly",
            "courseworkmaterials.readonly",
        )
    ),
    "canvas": (
        "url:GET|/api/v1/users/:user_id/profile",
        "url:GET|/api/v1/courses",
        "url:GET|/api/v1/courses/:course_id/modules",
        "url:GET|/api/v1/courses/:course_id/modules/:module_id/items",
        "url:GET|/api/v1/courses/:course_id/files",
        "url:GET|/api/v1/courses/:course_id/assignments",
        "url:GET|/api/v1/announcements",
    ),
}
OAuthProvider = Literal["gmail", "classroom", "canvas"]

def scopes_satisfied(provider, granted):
    granted = set(granted.split())

    if provider == "classroom":
        alias = "https://www.googleapis.com/auth/classroom.student-submissions.me.readonly"
        canonical = "https://www.googleapis.com/auth/classroom.coursework.me.readonly"

        if alias in granted:
            granted.add(canonical)

    return set(SCOPES[provider]).issubset(granted)



class OAuthStart(Model):
    authorization_url: str
    expires_in: int = 600


class OAuthComplete(Model):
    state: str = Field(min_length=30, max_length=120)
    code: str = Field(min_length=1, max_length=2048)
    interval_minutes: int | None = Field(default=60, ge=15, le=10080)


def _config(settings, provider):
    if provider == "canvas":
        if settings.canvas_base_url and settings.canvas_client_id and settings.canvas_client_secret:
            return (
                settings.canvas_base_url.rstrip("/"),
                "/login/oauth2/token",
                settings.canvas_client_id,
                settings.canvas_client_secret.get_secret_value(),
            )
    else:
        client_id = settings.gmail_client_id if provider == "gmail" else settings.classroom_client_id
        secret = settings.gmail_client_secret if provider == "gmail" else settings.classroom_client_secret
        if client_id and secret and (provider != "gmail" or settings.gmail_label_ids):
            return GOOGLE_TOKEN_ORIGIN, "/token", client_id, secret.get_secret_value()
    raise Problem(503, "provider_oauth_unconfigured")


def _digest(value):
    return hashlib.sha256(value.encode()).hexdigest()


def start(store, settings, provider):
    origin, _, client_id, _ = _config(settings, provider)
    store.profile(lock=True)
    store.run(
        "DELETE FROM nsu.oauth_states WHERE owner_id=%s AND (provider=%s OR expires_at<=now())",
        (store.owner, provider),
    )
    state, verifier = token_urlsafe(32), token_urlsafe(48)
    store.run(
        """INSERT INTO nsu.oauth_states(owner_id,digest,provider,verifier,expires_at)
        VALUES (%s,%s,%s,%s,now()+interval '10 minutes')""",
        (store.owner, _digest(state), provider, verifier),
    )
    canvas = provider == "canvas"
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).decode().rstrip("=")
    params = {
        "client_id": client_id,
        "response_type": "code",
        "state": state,
        "redirect_uri": settings.oauth_return_url,
        "scope": " ".join(SCOPES[provider] if canvas else ("openid", *SCOPES[provider])),
    }
    if not canvas:
        params.update(
            code_challenge=challenge, code_challenge_method="S256", access_type="offline", prompt="consent"
        )
    url = origin + "/login/oauth2/auth" if canvas else GOOGLE_AUTH
    return OAuthStart(authorization_url=url + "?" + urlencode(params))


def consume_state(store, provider, payload):
    row = store.one(
        """UPDATE nsu.oauth_states SET claimed=true WHERE owner_id=%s AND digest=%s AND provider=%s
        AND expires_at>now() AND NOT claimed RETURNING verifier""",
        (store.owner, _digest(payload.state), provider),
    )
    if row is None:
        raise Problem(400, "invalid_oauth_state")
    return row["verifier"]


def _tokens(doc, *, previous=None):
    credential = dict(previous or {})
    bearer_type = doc.get("token_type", "Bearer")
    if not isinstance(bearer_type, str) or bearer_type.lower() != "bearer" or not doc.get("access_token"):
        raise Problem(502, "provider_token_error")
    credential["access_token"] = doc["access_token"]
    if doc.get("refresh_token"):
        credential["refresh_token"] = doc["refresh_token"]
    seconds = int(doc.get("expires_in") or 3600)
    credential["expires_at"] = int(datetime.now(UTC).timestamp()) + seconds
    return credential


def exchange(settings, http, provider, payload, verifier):
    origin, path, client_id, secret = _config(settings, provider)
    data = {
        "client_id": client_id,
        "client_secret": secret,
        "code": payload.code,
        "grant_type": "authorization_code",
        "redirect_uri": settings.oauth_return_url,
    }
    if provider != "canvas":
        data["code_verifier"] = verifier
    doc = Client(origin, http).json(path, method="POST", data=data, allow=(400,))
    if doc is None:
        raise Problem(409, "provider_code_rejected")
    credential = _tokens(doc)
    if provider == "canvas":
        identity = (doc.get("user") or {}).get("id")
    else:

        if not scopes_satisfied(provider, doc.get("scope", "")):
            raise Problem(403, "provider_scope_incomplete")
        identity = (
            Client("https://openidconnect.googleapis.com", http, credential["access_token"])
            .json("/v1/userinfo")
            .get("sub")
        )
    if identity is None:
        raise Problem(502, "provider_identity_unavailable")
    credential["account_id"] = str(identity)
    return credential


def complete(store, provider, payload, credential, vault):
    store.profile(lock=True)
    claim = store.one(
        """DELETE FROM nsu.oauth_states WHERE owner_id=%s AND digest=%s AND provider=%s
        AND claimed AND expires_at>now() RETURNING digest""",
        (store.owner, _digest(payload.state), provider),
    )
    if claim is None:
        raise Problem(400, "invalid_oauth_state")
    return connect(store, provider, "live", payload.interval_minutes, credential, vault)


def renew(settings, http, provider, credential, *, force=False):
    if not force and credential.get("expires_at", 0) > int(datetime.now(UTC).timestamp()) + 90:
        return credential
    if not credential.get("refresh_token"):
        raise Problem(409, "provider_expired")
    origin, path, client_id, secret = _config(settings, provider)
    doc = Client(origin, http).json(
        path,
        method="POST",
        data={
            "client_id": client_id,
            "client_secret": secret,
            "grant_type": "refresh_token",
            "refresh_token": credential["refresh_token"],
        },
        allow=(400,),
    )
    if doc is None:
        raise Problem(409, "provider_expired")
    if provider != "canvas" and "scope" in doc and not scopes_satisfied(provider, doc["scope"]):
        raise Problem(409, "provider_expired")
    return _tokens(doc, previous=credential)


def revoke(http, provider, credential):
    if credential.get("unreadable_grant"):
        return "manual_required"
    if not credential.get("access_token"):
        return "not_applicable"
    if provider not in {"gmail", "classroom"}:
        return "manual_required"
    try:
        Client(GOOGLE_TOKEN_ORIGIN, http).json(
            "/revoke",
            method="POST",
            data={"token": credential.get("refresh_token") or credential["access_token"]},
        )
        return "revoked"
    except Exception:
        return "manual_required"
