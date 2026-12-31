"""Password-first setup and single-use recovery preserve the existing account."""

import asyncio

import pytest
from pydantic import SecretStr

from theos.storage import browser_access, browser_passwords, browser_recovery
from theos.storage.database import Database

from .test_browser_auth import browser

NEW_PASSWORD = "a quiet garden"


async def setup(client, **extra):
    assert (await client.post("/api/auth/login", json={"token": "a" * 32})).status_code == 200
    result = await client.post(
        "/api/auth/password",
        json={
            "password": "calm river days",
            "confirmation": "calm river days",
            **extra,
        },
    )
    assert result.status_code == 200, result.text
    return result.json()


@pytest.mark.parametrize(
    "password",
    ["calm river day", "littlegarden", ("quiet afternoons " * 8)[:128], "  cafe tables  "],
)
def test_relaxed_passwords_do_not_require_a_strength_score(password):
    salt, digest = browser_passwords.create(password, password, ["alice"])
    assert browser_passwords.verify(password, {"salt": salt, "digest": digest})


@pytest.mark.parametrize(
    "password", ["a" * 11, "a" * 129, "passwordpassword", "123456789012345", "calm\nriver days"]
)
def test_password_length_common_passwords_and_controls_still_rejected(password):
    with pytest.raises(ValueError):
        browser_passwords.create(password, password, [])


async def test_username_claim_is_atomic_and_retains_history_and_owner(runtime):
    conversation = runtime.db.create_session("alice", "model", "default")
    runtime.db.ensure_user("bob")
    runtime.db.execute(
        "INSERT INTO browser_login_aliases(alias,owner) VALUES ('reserved_name','bob')"
    )
    async with browser(runtime) as client:
        await setup(client, account="Short_Name")
        assert (await client.get("/api/auth/password")).json()["account"] == "short_name"
        before = runtime.db.one("SELECT * FROM browser_passwords WHERE owner='alice'")
        for account in ("bob", "BOB", "RESERVED_NAME", "bad-name", "ab"):
            rejected = await client.post(
                "/api/auth/password",
                json={
                    "account": account,
                    "password": NEW_PASSWORD,
                    "confirmation": NEW_PASSWORD,
                },
            )
            assert rejected.status_code == 400
            assert runtime.db.one("SELECT * FROM browser_passwords WHERE owner='alice'") == before
        await client.post("/api/auth/logout")
        for account in ("SHORT_NAME", "alice"):
            assert (
                await client.post(
                    "/api/auth/password/login",
                    json={
                        "account": account,
                        "password": "calm river days",
                    },
                )
            ).status_code == 200
            assert (await client.get("/api/me")).json()["id"] == "alice"
            assert (await client.get(f"/api/sessions/{conversation['id']}")).status_code == 200


async def test_configured_owner_username_is_case_insensitive_after_setup(runtime):
    async with browser(runtime) as client:
        await setup(client, account="alice")
        await client.post("/api/auth/logout")
        response = await client.post(
            "/api/auth/password/login",
            json={
                "account": "ALICE",
                "password": "calm river days",
            },
        )
        assert response.status_code == 200
        assert (await client.get("/api/me")).json()["id"] == "alice"


async def test_failed_recovery_commit_keeps_old_password_phrase_and_sessions(runtime, monkeypatch):
    async with browser(runtime) as client:
        created = await setup(client, generate_recovery=True)
        before = runtime.db.one("SELECT * FROM browser_passwords WHERE owner='alice'")
        phrase_before = runtime.db.one("SELECT * FROM browser_recovery_phrases WHERE owner='alice'")

        def fail_save(*args):
            raise ValueError("Recovery save failed.")

        monkeypatch.setattr(browser_recovery, "save", fail_save)
        response = await client.post(
            "/api/auth/recovery/reset",
            json={
                "account": "alice",
                "phrase": created["recovery_phrase"],
                "password": NEW_PASSWORD,
                "confirmation": NEW_PASSWORD,
            },
        )
        assert response.status_code == 400
        assert runtime.db.one("SELECT * FROM browser_passwords WHERE owner='alice'") == before
        assert (
            runtime.db.one("SELECT * FROM browser_recovery_phrases WHERE owner='alice'")
            == phrase_before
        )
        assert (await client.get("/api/me")).status_code == 200


async def test_recovery_resets_once_revokes_sessions_and_requires_normal_signin(runtime):
    conversation = runtime.db.create_session("alice", "model", "default")
    async with browser(runtime) as first, browser(runtime) as second, browser(runtime) as recovery:
        created = await setup(first, account="river_user", generate_recovery=True)
        phrase = created["recovery_phrase"]
        assert created["recovery_enabled"] is True
        assert created["account"] == "river_user"
        assert phrase not in repr(runtime.db.rows("SELECT * FROM browser_recovery_phrases"))
        assert len(browser_recovery.words()) == 1295
        assert len(phrase.split("-")) == 8
        assert all(word in browser_recovery.words() for word in phrase.split("-"))
        assert "recovery_phrase" not in (await first.get("/api/auth/password")).json()
        assert (
            await second.post(
                "/api/auth/password/login",
                json={
                    "account": "river_user",
                    "password": "calm river days",
                },
            )
        ).status_code == 200
        body = {
            "account": "RIVER_USER",
            "phrase": "  " + phrase.replace("-", " ").upper() + "  ",
            "password": NEW_PASSWORD,
            "confirmation": NEW_PASSWORD,
        }
        for invalid in ({**body, "account": "bob"}, {**body, "phrase": "wrong-phrase"}):
            response = await recovery.post("/api/auth/recovery/reset", json=invalid)
            assert response.status_code == 401
            assert response.json()["detail"] == "The username or recovery phrase is incorrect."
        response = await recovery.post(
            "/api/auth/recovery/reset", json={**body, "confirmation": "different"}
        )
        assert response.status_code == 400
        assert (await first.get("/api/me")).status_code == 200
        response = await recovery.post("/api/auth/recovery/reset", json=body)
        assert response.status_code == 200
        replacement = response.json()["recovery_phrase"]
        assert replacement != phrase
        assert "signed_in" not in response.json()
        assert response.headers["cache-control"] == "no-store"
        assert (await recovery.get("/api/me")).status_code == 401
        assert (await first.get("/api/me")).status_code == 401
        assert (await second.get("/api/me")).status_code == 401
        assert (await recovery.post("/api/auth/recovery/reset", json=body)).status_code == 401
        assert (
            await first.post(
                "/api/auth/password/login",
                json={
                    "account": "river_user",
                    "password": "calm river days",
                },
            )
        ).status_code == 401
        assert (
            await first.post(
                "/api/auth/password/login",
                json={
                    "account": "river_user",
                    "password": NEW_PASSWORD,
                },
            )
        ).status_code == 200
        assert (await first.get(f"/api/sessions/{conversation['id']}")).status_code == 200
        assert (await first.get("/api/dashboard")).status_code == 200
        assert (
            await recovery.post(
                "/api/auth/recovery/reset",
                json={
                    **body,
                    "phrase": replacement,
                },
            )
        ).status_code == 200


async def test_recovery_is_optional_can_be_replaced_removed_and_not_retrieved(runtime):
    async with browser(runtime) as client:
        assert (
            await client.post("/api/auth/recovery", json={"password": "calm river days"})
        ).status_code == 401
        created = await setup(client)
        assert created["recovery_enabled"] is False and "recovery_phrase" not in created
        assert (
            await client.post("/api/auth/recovery", json={"password": "wrong"})
        ).status_code == 400
        assert (await client.get("/api/me")).status_code == 200
        phrases = []
        for _ in range(2):
            response = await client.post("/api/auth/recovery", json={"password": "calm river days"})
            assert response.status_code == 200
            phrases.append(response.json()["recovery_phrase"])
        assert phrases[0] != phrases[1]
        for old in phrases[:1]:
            assert (
                await client.post(
                    "/api/auth/recovery/reset",
                    json={
                        "account": "alice",
                        "phrase": old,
                        "password": NEW_PASSWORD,
                        "confirmation": NEW_PASSWORD,
                    },
                )
            ).status_code == 401
        result = await client.request(
            "DELETE", "/api/auth/recovery", json={"password": "calm river days"}
        )
        assert result.json()["recovery_enabled"] is False
        assert not runtime.db.rows("SELECT * FROM browser_recovery_phrases")


async def test_recovery_attempts_share_account_limit_across_aliases_and_addresses(runtime):
    runtime.settings.frontend_secret = SecretStr("s" * 32)
    async with browser(runtime) as client:
        client.headers["X-Theos-Frontend-Secret"] = "s" * 32
        created = await setup(client, account="river_user", generate_recovery=True)
        for number in range(1, 21):
            client.headers["X-Theos-Client-IP"] = f"203.0.113.{number}"
            result = await client.post(
                "/api/auth/recovery/reset",
                json={
                    "account": "river_user" if number % 2 else "alice",
                    "phrase": "incorrect",
                    "password": NEW_PASSWORD,
                    "confirmation": NEW_PASSWORD,
                },
            )
            assert result.status_code == 401
        client.headers["X-Theos-Client-IP"] = "203.0.113.21"
        blocked = await client.post(
            "/api/auth/recovery/reset",
            json={
                "account": "RIVER_USER",
                "phrase": created["recovery_phrase"],
                "password": NEW_PASSWORD,
                "confirmation": NEW_PASSWORD,
            },
        )
        assert blocked.status_code == 429 and blocked.headers["retry-after"] == "900"
        assert (
            await client.post(
                "/api/auth/password/login",
                json={
                    "account": "river_user",
                    "password": "calm river days",
                },
            )
        ).status_code == 429
        assert created["recovery_phrase"] not in repr(
            runtime.db.rows("SELECT * FROM browser_login_attempts")
        )


async def test_recovery_routes_reject_csrf_and_redact_invalid_secret_bodies(runtime):
    async with browser(runtime) as client:
        created = await setup(client, generate_recovery=True)
        body = {
            "account": "alice",
            "phrase": created["recovery_phrase"],
            "password": NEW_PASSWORD,
            "confirmation": NEW_PASSWORD,
        }
        for path in ("/api/auth/recovery", "/api/auth/recovery/reset"):
            response = await client.post(path, json=body, headers={"Origin": "https://wrong.test"})
            assert response.status_code == 403
            response = await client.post(
                path, json={**body, "password": {"secret": "private-value"}}
            )
            assert response.status_code == 422
            assert "private-value" not in response.text
            assert created["recovery_phrase"] not in response.text
        response = await client.post("/api/auth/recovery/reset", content=b"x" * 8193)
        assert response.status_code == 413


async def test_password_changes_and_token_rotation_invalidate_recovery(runtime):
    async with browser(runtime) as client:
        created = await setup(client, generate_recovery=True)
        runtime.settings.users["alice"] = SecretStr("c" * 32)
        result = await client.post(
            "/api/auth/recovery/reset",
            json={
                "account": "alice",
                "phrase": created["recovery_phrase"],
                "password": NEW_PASSWORD,
                "confirmation": NEW_PASSWORD,
            },
        )
        assert result.status_code == 401
        assert (await client.post("/api/auth/login", json={"token": "c" * 32})).status_code == 200
        result = await client.post(
            "/api/auth/password",
            json={
                "password": NEW_PASSWORD,
                "confirmation": NEW_PASSWORD,
                "generate_recovery": True,
            },
        )
        assert result.json()["recovery_enabled"] is True
        assert (
            await client.post(
                "/api/auth/password",
                json={
                    "password": NEW_PASSWORD,
                    "confirmation": NEW_PASSWORD,
                },
            )
        ).json()["recovery_enabled"] is False
        assert not runtime.db.rows("SELECT * FROM browser_recovery_phrases")
        await client.post("/api/auth/recovery", json={"password": NEW_PASSWORD})
        await client.delete("/api/auth/password")
        assert not runtime.db.rows("SELECT * FROM browser_recovery_phrases")


async def test_revocation_while_hashing_prevents_recovery_commit(runtime, monkeypatch):
    async with browser(runtime) as client:
        created = await setup(client, generate_recovery=True)
        from theos.transports.browser import auth

        original = auth.to_thread.run_sync

        async def revoke_after_hash(function, *args):
            result = await original(function, *args)
            if function is browser_recovery.create:
                browser_access.revoke(runtime.db, "alice")
            return result

        monkeypatch.setattr(auth.to_thread, "run_sync", revoke_after_hash)
        response = await client.post(
            "/api/auth/recovery/reset",
            json={
                "account": "alice",
                "phrase": created["recovery_phrase"],
                "password": NEW_PASSWORD,
                "confirmation": NEW_PASSWORD,
            },
        )
        assert response.status_code == 401
        assert not runtime.db.rows("SELECT * FROM browser_passwords")


def test_recovery_record_survives_restart(settings):
    db = Database(settings.data_dir)
    try:
        db.ensure_user("alice")
        salt, digest = browser_passwords.create(NEW_PASSWORD, NEW_PASSWORD, [])
        browser_passwords.save(settings, db, "alice", salt, digest)
        phrase, salt, digest = browser_recovery.create()
        browser_recovery.save(settings, db, "alice", salt, digest)
    finally:
        db.close()
    db = Database(settings.data_dir)
    try:
        assert browser_recovery.verify(phrase, browser_recovery.for_owner(settings, db, "alice"))
    finally:
        db.close()


async def test_two_simultaneous_recoveries_consume_the_phrase_once(runtime):
    async with browser(runtime) as client:
        created = await setup(client, generate_recovery=True)
        body = {
            "account": "alice",
            "phrase": created["recovery_phrase"],
            "password": NEW_PASSWORD,
            "confirmation": NEW_PASSWORD,
        }
        responses = await asyncio.gather(
            *(client.post("/api/auth/recovery/reset", json=body) for _ in range(2))
        )
        assert sorted(response.status_code for response in responses) == [200, 401]
