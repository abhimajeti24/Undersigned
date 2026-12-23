"""Who is asking. The website uses a signed cookie, and the MCP server uses OAuth tokens."""

import base64
import hashlib
import hmac
import json
import logging
import os
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from functools import lru_cache

import jwt

SESSION_SECONDS = 7 * 24 * 3600
SIGN_IN_SECONDS = 600
API = "https://api.workos.com/user_management"
LOCAL = {"127.0.0.1", "::1", "localhost"}
DEV_USER = "dev-user"
log = logging.getLogger(__name__)


class SignInFailed(Exception):
    pass


def dev_login() -> bool:
    """One-click sign-in for working on your own machine. Refuses to run anywhere public."""
    if os.environ.get("DEV_LOGIN") != "1":
        return False
    host = os.environ.get("HOST", "127.0.0.1")
    if host not in LOCAL or os.environ.get("PUBLIC_URL") or os.environ.get("K_SERVICE"):
        raise RuntimeError("DEV_LOGIN lets anyone in, so it only works on a private local address.")
    return True


def configured() -> bool:
    return bool(os.environ.get("WORKOS_CLIENT_ID") and os.environ.get("WORKOS_API_KEY"))


@lru_cache(maxsize=1)
def _secret() -> str:
    value = os.environ.get("SESSION_SECRET", "")
    if len(value) >= 32:
        return value
    if dev_login():
        return secrets.token_hex(32)  # sessions end when the program restarts, which is fine here
    raise RuntimeError("SESSION_SECRET must be set to at least 32 random characters.")


def seal(purpose: str, seconds: int, **values: str) -> str:
    claims = {**values, "aud": purpose, "exp": int(time.time()) + seconds}
    return jwt.encode(claims, _secret(), algorithm="HS256")


def unseal(purpose: str, token: str | None) -> dict | None:
    if not token:
        return None
    try:
        # The purpose stops one kind of cookie from being used as another.
        return jwt.decode(
            token, _secret(), algorithms=["HS256"], audience=purpose, options={"require": ["exp"]}
        )
    except jwt.InvalidTokenError:
        return None


def _redirect_uri() -> str:
    return os.environ["PUBLIC_URL"].rstrip("/") + "/auth/callback"


def begin_sign_in() -> tuple[str, str]:
    """Where to send the browser, and a sealed value to keep until it comes back."""
    state, verifier = secrets.token_urlsafe(24), secrets.token_urlsafe(48)
    digest = hashlib.sha256(verifier.encode()).digest()
    query = {
        "client_id": os.environ["WORKOS_CLIENT_ID"],
        "redirect_uri": _redirect_uri(),
        "response_type": "code",
        "provider": "authkit",
        "state": state,
        "code_challenge": base64.urlsafe_b64encode(digest).rstrip(b"=").decode(),
        "code_challenge_method": "S256",
    }
    url = f"{API}/authorize?{urllib.parse.urlencode(query)}"
    return url, seal("sign-in", SIGN_IN_SECONDS, state=state, verifier=verifier)


def finish_sign_in(code: str, state: str, sealed: str | None) -> str:
    """The user's id, once the reply is shown to belong to the sign-in this browser started."""
    started = unseal("sign-in", sealed)
    if not started or not hmac.compare_digest(started["state"].encode(), state.encode()):
        raise SignInFailed("That sign-in link has expired. Please try again.")
    body = {
        "client_id": os.environ["WORKOS_CLIENT_ID"],
        "client_secret": os.environ["WORKOS_API_KEY"],
        "grant_type": "authorization_code",
        "code": code,
        "code_verifier": started["verifier"],
    }
    request = urllib.request.Request(
        f"{API}/authenticate",
        data=json.dumps(body).encode(),
        headers={"Content-Type": "application/json", "User-Agent": "contract-agent"},
    )
    try:
        with urllib.request.urlopen(request, timeout=15) as reply:
            return json.load(reply)["user"]["id"]
    except (urllib.error.URLError, KeyError, ValueError) as e:
        raise SignInFailed("Sign-in did not work. Please try again.") from e


def forget(user: str) -> None:
    """Delete the sign-in record as well, because that is where the email address is."""
    if not configured():
        return
    request = urllib.request.Request(
        f"{API}/users/{urllib.parse.quote(user, safe='')}",
        method="DELETE",
        headers={
            "Authorization": f"Bearer {os.environ['WORKOS_API_KEY']}",
            "User-Agent": "contract-agent",
        },
    )
    try:
        urllib.request.urlopen(request, timeout=15).close()
    except OSError as e:
        if getattr(e, "code", None) != 404:  # already gone is what we wanted
            # The contracts are deleted by now. A person has to finish this from the WorkOS dashboard.
            log.error("sign-in record %s still has to be deleted: %s", user, type(e).__name__)


@lru_cache(maxsize=1)
def _keys(domain: str) -> jwt.PyJWKClient:
    return jwt.PyJWKClient(f"{domain}/oauth2/jwks", cache_keys=True, timeout=10)


def verify_access_token(token: str, domain: str, resource: str) -> dict | None:
    """Claims of an OAuth token made for our MCP server, or None if anything about it is wrong.

    Checking the audience matters most. Without it, a token given to some other service could be
    passed on to ours.
    """
    try:
        key = _keys(domain).get_signing_key_from_jwt(token)
        claims = jwt.decode(
            token,
            key.key,
            algorithms=["RS256"],
            issuer=domain,
            audience=resource,
            options={"require": ["exp", "iss", "aud", "sub"]},
        )
    except (jwt.InvalidTokenError, jwt.PyJWKClientError):
        return None
    return None if claims.get("sub_profile") == "ai_agent" else claims
