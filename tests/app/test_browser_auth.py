"""Browser sessions protect existing owners without retaining access tokens in JavaScript."""

import time

import httpx
from pydantic import SecretStr

from theos.server import create_app
from theos.storage import browser_access

HEADERS = {"X-Theos-Request": "1", "Origin": "https://theos.test"}


def browser(runtime):
    runtime.settings.web_url = "https://theos.test"
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=create_app(runtime.settings, runtime)),
        base_url="https://theos.test",
        headers=HEADERS,
    )


async def test_login_issues_protected_opaque_session_and_logout_revokes_it(runtime):
    async with browser(runtime) as client:
        assert (await client.get("/api/me")).status_code == 401
        result = await client.post("/api/auth/login", json={"token": "a" * 32})
        assert result.status_code == 200
        assert result.json() == {"signed_in": True}
        session = client.cookies.get("__Host-theos-session")
        assert session and session != "a" * 32
        cookie = result.headers.get_list("set-cookie")[0]
        assert all(flag in cookie for flag in ("HttpOnly", "Secure", "SameSite=strict", "Path=/"))
        assert "Domain=" not in cookie
        assert result.headers["cache-control"] == "no-store"
        assert (await client.get("/api/me")).json()["id"] == "alice"
        assert (await client.get("/api/dashboard")).status_code == 200
        stored = runtime.db.one("SELECT * FROM browser_credentials WHERE kind='session'")
        assert stored["token_hash"] == browser_access.fingerprint(session)
        assert session not in str(stored)
        assert (await client.post("/api/auth/logout")).status_code == 200
        assert (await client.get("/api/me")).status_code == 401
        client.cookies.set("__Host-theos-session", session, domain="theos.test", path="/")
        assert (await client.get("/api/me")).status_code == 401


async def test_cookie_mutations_reject_csrf_and_login_rotates_session(runtime):
    async with browser(runtime) as client:
        for headers in ({"X-Theos-Request": ""}, {"Origin": "https://evil.test"}):
            result = await client.post("/api/auth/login", json={"token": "a" * 32}, headers=headers)
            assert result.status_code == 403
        await client.post("/api/auth/login", json={"token": "a" * 32})
        old = client.cookies.get("__Host-theos-session")
        await client.post("/api/auth/login", json={"token": "b" * 32})
        assert client.cookies.get("__Host-theos-session") != old
        assert (await client.get("/api/me")).json()["id"] == "bob"
        assert (await client.get("/api/dashboard")).status_code == 403
        assert browser_access.credential_owner(runtime.settings, runtime.db, old, "session") is None
        assert (
            await client.post("/api/sessions", json={}, headers={"Origin": "https://evil.test"})
        ).status_code == 403


async def test_session_idle_and_absolute_expiry_and_configured_token_rotation(runtime):
    async with browser(runtime) as client:

        async def sign_in():
            result = await client.post("/api/auth/login", json={"token": "a" * 32})
            assert result.status_code == 200

        await sign_in()
        runtime.db.execute(
            "UPDATE browser_session_metadata SET last_used=?",
            (time.time() - browser_access.SESSION_IDLE_SECONDS - 1,),
        )
        assert (await client.get("/api/me")).status_code == 401
        await sign_in()
        runtime.db.execute("UPDATE browser_credentials SET expires=0 WHERE kind='session'")
        assert (await client.get("/api/me")).status_code == 401
        await sign_in()
        runtime.settings.users["alice"] = SecretStr("c" * 32)
        assert (await client.get("/api/me")).status_code == 401
        runtime.settings.users.pop("alice")
        assert (await client.get("/api/me")).status_code == 401


async def test_login_rate_limit_uses_persistent_records_and_generic_failures(runtime):
    async with browser(runtime) as client:
        for _ in range(20):
            result = await client.post("/api/auth/login", json={"token": "unknown-secret"})
            assert result.status_code == 401
            assert "unknown-secret" not in result.text
        result = await client.post("/api/auth/login", json={"token": "a" * 32})
        assert result.status_code == 429 and result.headers["retry-after"] == "900"
        assert "unknown-secret" not in str(runtime.db.rows("SELECT * FROM browser_login_attempts"))
        runtime.db.execute("UPDATE browser_login_attempts SET attempted=0")
        assert (await client.post("/api/auth/login", json={"token": "a" * 32})).status_code == 200


async def test_frontend_credential_protects_cookie_requests_and_preserves_terminal_tokens(runtime):
    runtime.settings.frontend_secret = SecretStr("private-service-secret-" + "s" * 32)
    async with browser(runtime) as client:
        assert (await client.post("/api/auth/login", json={"token": "a" * 32})).status_code == 403
        client.headers["X-Theos-Frontend-Secret"] = (
            runtime.settings.frontend_secret.get_secret_value()
        )
        assert (await client.post("/api/auth/login", json={"token": "a" * 32})).status_code == 200
        assert (await client.get("/api/me")).status_code == 200
        del client.headers["X-Theos-Frontend-Secret"]
        assert (await client.get("/api/me")).status_code == 403
        assert (
            await client.get("/api/me", headers={"Authorization": "Bearer " + "a" * 32})
        ).status_code == 200


async def test_trusted_frontend_client_addresses_have_separate_login_limits(runtime):
    runtime.settings.frontend_secret = SecretStr("private-service-secret-" + "s" * 32)
    async with browser(runtime) as client:
        client.headers["X-Theos-Frontend-Secret"] = (
            runtime.settings.frontend_secret.get_secret_value()
        )
        client.headers["X-Theos-Client-IP"] = "203.0.113.10"
        for _ in range(20):
            assert (
                await client.post("/api/auth/login", json={"token": "invalid"})
            ).status_code == 401
        assert (await client.post("/api/auth/login", json={"token": "a" * 32})).status_code == 429
        client.headers["X-Theos-Client-IP"] = "203.0.113.11"
        assert (await client.post("/api/auth/login", json={"token": "a" * 32})).status_code == 200


async def test_optional_password_lifecycle_and_cookie_only_management(runtime):
    path = "/api/auth/password"
    password = "  orchid spanner midnight comet  "
    login = {"account": "alice", "password": password}
    async with browser(runtime) as first, browser(runtime) as second:
        assert (
            await first.get(path, headers={"Authorization": "Bearer " + "a" * 32})
        ).status_code == 401
        assert (await first.post("/api/auth/login", json={"token": "a" * 32})).status_code == 200
        assert (await first.get(path)).json() == {
            "account": "alice",
            "enabled": False,
            "recovery_enabled": False,
        }
        for value in ("too short", "passwordpassword", "123456789012345"):
            rejected = await first.post(path, json={"password": value, "confirmation": value})
            assert rejected.status_code == 400
            assert value not in rejected.text
        assert (await first.post(path, json={"password": password})).status_code == 422
        assert password not in (await first.post(path, content=f'{{"password":"{password}"')).text
        assert (
            await first.post(path, json={"password": password, "confirmation": "different"})
        ).status_code == 400
        assert (
            await first.post(
                path,
                json={"password": password, "confirmation": password},
                headers={"Origin": "https://wrong.test"},
            )
        ).status_code == 403
        assert (
            await first.post(path, json={"password": password, "confirmation": password})
        ).json()["enabled"]
        assert password not in repr(runtime.db.rows("SELECT * FROM browser_passwords"))
        for rejected in ({**login, "account": "bob"}, {**login, "password": password.strip()}):
            result = await second.post(path + "/login", json=rejected)
            assert result.status_code == 401
            assert result.json()["detail"] == "The username or password is incorrect."
        result = await second.post(path + "/login", json=login)
        assert result.status_code == 200
        assert "HttpOnly" in result.headers["set-cookie"]
        assert (await second.get("/api/me")).json()["id"] == "alice"
        assert (await second.get("/api/dashboard")).status_code == 200
        replacement = "rainfall lantern compass reef"
        assert (
            await first.post(path, json={"password": replacement, "confirmation": replacement})
        ).status_code == 200
        assert (await second.get("/api/me")).status_code == 401
        assert (await second.post(path + "/login", json=login)).status_code == 401
        assert (
            await second.post(path + "/login", json={**login, "password": replacement})
        ).status_code == 200
        runtime.settings.users["alice"] = SecretStr("c" * 32)
        assert (await second.get("/api/me")).status_code == 401
        assert (
            await second.post(path + "/login", json={**login, "password": replacement})
        ).status_code == 401
        assert (await first.post("/api/auth/login", json={"token": "c" * 32})).status_code == 200
        assert (await first.delete(path)).json() == {
            "account": "alice",
            "enabled": False,
            "recovery_enabled": False,
        }
        assert (await first.get("/api/me")).status_code == 200


async def test_password_alias_keeps_owner_and_shares_login_limit(runtime):
    from theos.storage import browser_passwords

    password = "orchid spanner midnight comet"
    runtime.db.ensure_user("alice")
    salt, digest = browser_passwords.create(password, password, ["alice", "shortname"])
    browser_passwords.save(runtime.settings, runtime.db, "alice", salt, digest)
    runtime.db.execute(
        "INSERT INTO browser_login_aliases(alias,owner) VALUES (?,?)",
        ("shortname", "alice"),
    )
    async with browser(runtime) as client:
        for account in ("shortname", "SHORTNAME", "alice"):
            result = await client.post(
                "/api/auth/password/login", json={"account": account, "password": password}
            )
            assert result.status_code == 200
            assert (await client.get("/api/me")).json()["id"] == "alice"
            assert (await client.get("/api/auth/password")).json()["account"] == "shortname"
            await client.post("/api/auth/logout")

        runtime.settings.frontend_secret = SecretStr("s" * 32)
        client.headers["X-Theos-Frontend-Secret"] = "s" * 32
        for number in range(1, 21):
            client.headers["X-Theos-Client-IP"] = f"203.0.113.{number}"
            account = "shortname" if number % 2 else "alice"
            result = await client.post(
                "/api/auth/password/login", json={"account": account, "password": "wrong"}
            )
            assert result.status_code == 401
        client.headers["X-Theos-Client-IP"] = "203.0.113.21"
        blocked = await client.post(
            "/api/auth/password/login", json={"account": "SHORTNAME", "password": password}
        )
        assert blocked.status_code == 429


async def test_password_failures_are_limited_by_account_across_addresses(runtime):
    path = "/api/auth/password/login"
    runtime.settings.frontend_secret = SecretStr("s" * 32)
    async with browser(runtime) as client:
        client.headers["X-Theos-Frontend-Secret"] = "s" * 32
        body = {"account": "alice", "password": "short"}
        for address in range(1, 21):
            client.headers["X-Theos-Client-IP"] = f"203.0.113.{address}"
            assert (await client.post(path, json=body)).status_code == 401
        client.headers["X-Theos-Client-IP"] = "203.0.113.21"
        blocked = await client.post(path, json=body)
        assert blocked.status_code == 429 and blocked.headers["retry-after"] == "900"
        assert (await client.post("/api/auth/login", json={"token": "a" * 32})).status_code == 200
