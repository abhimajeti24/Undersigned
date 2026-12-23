"""Sign-in and token checks, with a fake WorkOS."""

import io
import json
import time
import urllib.error
import urllib.parse

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from contracts import auth

DOMAIN, RESOURCE = "https://example.authkit.app", "https://mcp.example.com/mcp"
KEY = rsa.generate_private_key(public_exponent=65537, key_size=2048)
OTHER = rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture(autouse=True)
def setup(monkeypatch):
    for k, v in {
        "SESSION_SECRET": "x" * 40,
        "WORKOS_CLIENT_ID": "client_1",
        "WORKOS_API_KEY": "key_1",
        "PUBLIC_URL": "https://app.example.com/",
    }.items():
        monkeypatch.setenv(k, v)
    auth._secret.cache_clear()
    yield
    auth._secret.cache_clear()


def test_sign_in_round_trip(monkeypatch):
    url, sealed = auth.begin_sign_in()
    query = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(url).query))
    assert query["redirect_uri"] == "https://app.example.com/auth/callback"
    sent = []

    def urlopen(request, timeout):
        sent.append(json.loads(request.data))
        return io.BytesIO(json.dumps({"user": {"id": "user_1"}}).encode())

    monkeypatch.setattr(auth.urllib.request, "urlopen", urlopen)
    assert auth.finish_sign_in("code", query["state"], sealed) == "user_1"
    assert sent[0]["code"] == "code" and sent[0]["code_verifier"]
    # Another person's link, or a browser that never started a sign-in.
    for state, cookie in (("wrong", sealed), (query["state"], None), ("é", sealed)):
        with pytest.raises(auth.SignInFailed):
            auth.finish_sign_in("code", state, cookie)
    assert len(sent) == 1


def test_deleting_an_account_deletes_the_sign_in_too(monkeypatch, caplog):
    monkeypatch.setenv("WORKOS_CLIENT_ID", "client_1")
    monkeypatch.setenv("WORKOS_API_KEY", "sk_test")
    sent = []

    def urlopen(request, timeout):
        sent.append(request)
        if len(sent) == 1:
            return io.BytesIO(b"")
        raise urllib.error.HTTPError(request.full_url, {2: 404, 3: 500}[len(sent)], "", {}, None)

    monkeypatch.setattr(auth.urllib.request, "urlopen", urlopen)
    auth.forget("user_1/../user_2")
    assert sent[0].method == "DELETE" and sent[0].full_url.endswith("/users/user_1%2F..%2Fuser_2")
    assert sent[0].get_header("Authorization") == "Bearer sk_test"
    auth.forget("user_1")
    assert not caplog.records
    auth.forget("user_1")  # not deleted, and somebody has to know
    assert "user_1" in caplog.text and "sk_test" not in caplog.text


@pytest.fixture
def keys(monkeypatch):
    class Keys:
        def get_signing_key_from_jwt(self, token):
            return type("K", (), {"key": KEY.public_key()})

    monkeypatch.setattr(auth, "_keys", lambda domain: Keys())


def token(key=KEY, algorithm="RS256", **changes):
    claims = {"sub": "user_1", "iss": DOMAIN, "aud": RESOURCE, "exp": time.time() + 60} | changes
    return jwt.encode({k: v for k, v in claims.items() if v is not None}, key, algorithm=algorithm)


def test_a_good_token(keys):
    assert auth.verify_access_token(token(), DOMAIN, RESOURCE)["sub"] == "user_1"


@pytest.mark.parametrize(
    "bad",
    [
        {"exp": 1},
        {"exp": None},
        {"iss": "https://evil.example"},
        {"aud": "https://another-service.example"},
        {"aud": None},
        {"sub": None},
        {"sub_profile": "ai_agent"},
        {"key": OTHER},
        {"key": "a shared secret that is long enough to be used", "algorithm": "HS256"},
    ],
)
def test_bad_tokens(keys, bad):
    assert auth.verify_access_token(token(**bad), DOMAIN, RESOURCE) is None
    assert auth.verify_access_token("not.a.token", DOMAIN, RESOURCE) is None
