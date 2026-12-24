"""Security & functional tests for the hardened `/socials` FastAPI console and email digest."""

from __future__ import annotations

from fastapi.testclient import TestClient

from notme.models import (
    ChannelTier,
    InboundMessage,
    ItemStatus,
    MessageKind,
    TriageAction,
    TriageCategory,
    TriageResult,
)
from notme.notifications import EmailDigestNotifier
from notme.web import create_web_app
from notme.web.auth import generate_token, hash_password, sha256_token
from _fakes import FakeAdapter, FakeLLMRouter, FakeSignalNotifier


def _make_client(monkeypatch, sample_config, db, standard, llm=None):
    pw_hash = hash_password("SuperSecretPass123!")
    monkeypatch.setenv("NOTME_ADMIN_PASSWORD_HASH", pw_hash)
    monkeypatch.delenv("NOTME_ADMIN_TOTP_SECRET", raising=False)
    adapters = {acc.id: FakeAdapter(acc, db, standard) for acc in sample_config.accounts}
    app = create_web_app(
        sample_config,
        db=db,
        adapters=adapters,
        llm=llm or FakeLLMRouter(),
        signal_notifier=FakeSignalNotifier(),
    )
    return TestClient(app), adapters


def _login(client: TestClient) -> str:
    resp = client.post(
        "/socials/login",
        data={"username": "admin", "password": "SuperSecretPass123!"},
        follow_redirects=False,
    )
    assert resp.status_code == 303
    page = client.get("/socials/")
    assert page.status_code == 200
    # Extract csrf token from meta tag
    marker = 'name="csrf-token" content="'
    idx = page.text.index(marker) + len(marker)
    return page.text[idx : page.text.index('"', idx)]


def test_web_auth_headers_csrf_xss_and_actions(monkeypatch, sample_config, db, standard) -> None:
    llm = FakeLLMRouter(
        [
            {
                "draft_reply": "Vďaka za podnet, riešime to priamo cez Signal.",
                "rule_condition": "Podnet k bezpečnosti",
                "rule_instruction": "Poďakuj a nasmeruj na Signal.",
                "rule_topic": "security",
            }
        ]
    )
    client, adapters = _make_client(monkeypatch, sample_config, db, standard, llm=llm)

    # 1. Unauthenticated access blocked
    assert client.get("/socials/", follow_redirects=False).status_code == 303
    assert client.post("/socials/api/mode", json={"mode": "live"}).status_code == 401

    # 2. Seed an item containing hostile XSS + javascript: permalink
    acc = sample_config.accounts[0]
    xss_text = '<script>alert("xss")</script><img src=x onerror=alert(1)>'
    msg = InboundMessage(
        account_id=acc.id,
        account_name=acc.name,
        account_group=acc.group,
        platform=acc.platform,
        tier=ChannelTier.TIER_2_READ,
        kind=MessageKind.COMMENT,
        external_id="xss-1",
        thread_id="thr-xss",
        author_id="evil-1",
        author_handle='"><script>evil()</script>',
        author_name="<b>Attacker</b>",
        text=xss_text,
        permalink="javascript:alert(1)",
    )
    item_id = db.insert_item(
        msg,
        TriageResult(
            action=TriageAction.REVIEW_QUEUE,
            category=TriageCategory.BUSINESS_LEAD,
            language="sk",
            draft_reply="Návrh odpovede 🤖 AI agent (notme.chat)",
            rationale="Biznis dopyt",
        ),
        ItemStatus.PENDING_REVIEW,
    )

    # 3. Login + verify strict security headers
    csrf = _login(client)
    dash = client.get("/socials/")
    assert dash.status_code == 200
    assert "default-src 'self'" in dash.headers["content-security-policy"]
    assert dash.headers["x-frame-options"] == "DENY"
    assert dash.headers["x-content-type-options"] == "nosniff"
    assert dash.headers["referrer-policy"] == "no-referrer"

    # 4. Verify XSS payload & javascript: URI are strictly escaped/blocked!
    assert '<script>alert("xss")</script>' not in dash.text
    assert "&lt;script&gt;alert(&#34;xss&#34;)&lt;/script&gt;" in dash.text
    assert "javascript:alert(1)" not in dash.text

    # 5. Also verify Email Digest escapes XSS cleanly!
    digest = EmailDigestNotifier(sample_config, db)
    _subj, _plain, html_body, counts = digest.render_digest()
    assert counts["pending"] == 1
    assert '<script>alert("xss")</script>' not in html_body
    assert "&lt;script&gt;alert(&quot;xss&quot;)&lt;/script&gt;" in html_body

    # 6. CSRF enforcement on POST mutation
    bad_csrf = client.post("/socials/api/mode", json={"mode": "live"}, headers={"X-CSRF-Token": "wrong"})
    assert bad_csrf.status_code == 403

    # 7. Prompt regeneration + learning rule creation (public comment -> no AI footer by default)
    r_prompt = client.post(
        f"/socials/api/items/{item_id}/prompt",
        json={"prompt": "Poďakuj a nasmeruj ho na Signal", "save_rule": True, "scope_account": "*"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_prompt.status_code == 200
    assert r_prompt.json()["rule"] is not None
    assert "Signal" in r_prompt.json()["draft_reply"]
    assert "🤖 AI agent" not in r_prompt.json()["draft_reply"]

    # 8. Approve & Send dispatches through adapter
    r_approve = client.post(
        f"/socials/api/items/{item_id}/approve",
        json={"reply_text": "Schválená odpoveď 🤖 AI agent (notme.chat)"},
        headers={"X-CSRF-Token": csrf},
    )
    assert r_approve.status_code == 200
    assert len(adapters[acc.id].sent_replies) == 1
    assert db.get_item(item_id)["status"] == ItemStatus.SENT_APPROVED.value

    # 9. Mode switch works with valid CSRF
    r_mode = client.post("/socials/api/mode", json={"mode": "live"}, headers={"X-CSRF-Token": csrf})
    assert r_mode.status_code == 200
    assert db.get_runtime_mode(sample_config.runtime.mode).value == "live"


def test_magic_link_single_use_and_login_rate_limit(monkeypatch, sample_config, db, standard) -> None:
    client, _ = _make_client(monkeypatch, sample_config, db, standard)

    # Single-use magic link (GET renders confirm button without consuming; POST consumes once!)
    raw_tok = generate_token(32)
    db.create_magic_link(sha256_token(raw_tok), username="admin", ttl_minutes=15)
    r_get = client.get(f"/socials/magic?token={raw_tok}", follow_redirects=False)
    assert r_get.status_code == 200  # GET pre-fetch does NOT consume token!
    r1 = client.post("/socials/magic", data={"token": raw_tok}, follow_redirects=False)
    assert r1.status_code == 303
    # Replay must fail!
    client.cookies.clear()
    r2 = client.post("/socials/magic", data={"token": raw_tok}, follow_redirects=False)
    assert r2.status_code == 401

    # Brute-force rate limit (>10 failed attempts -> 429) — even with spoofed leftmost X-Forwarded-For!
    for i in range(10):
        resp = client.post(
            "/socials/login",
            data={"username": "admin", "password": "wrong"},
            headers={"X-Forwarded-For": f"10.0.0.{i}, 198.51.100.77"},
        )
        assert resp.status_code == 401
    blocked = client.post(
        "/socials/login",
        data={"username": "admin", "password": "wrong"},
        headers={"X-Forwarded-For": "10.0.0.99, 198.51.100.77"},
    )
    assert blocked.status_code == 429


def _make_es256_cose_key(pub_key) -> bytes:
    """Encode an EC P-256 public key into CBOR COSE_Key bytes."""
    import cbor2

    nums = pub_key.public_numbers()
    cose = {
        1: 2,  # kty: EC2
        3: -7,  # alg: ES256
        -1: 1,  # crv: P-256
        -2: nums.x.to_bytes(32, "big"),
        -3: nums.y.to_bytes(32, "big"),
    }
    return cbor2.dumps(cose)


def test_passkey_registration_login_replay_origin_and_sign_count(
    monkeypatch, sample_config, db, standard
) -> None:
    import hashlib
    import json
    import struct
    import cbor2
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.asymmetric import ec
    from webauthn.helpers import bytes_to_base64url

    client, _ = _make_client(monkeypatch, sample_config, db, standard)
    rp_id = "example.com"
    origin = "https://example.com"

    # 1. Unauthenticated passkey endpoints blocked; login page hides passkey button when 0 keys
    assert client.get("/socials/passkeys", follow_redirects=False).status_code == 303
    assert client.post("/socials/api/passkeys/register/options").status_code == 401
    assert client.post("/socials/api/passkeys/login/options").status_code == 400
    login_html = client.get("/socials/login").text
    assert 'id="btn-passkey-login"' not in login_html

    # 2. Authenticate with password and verify CSRF protection on register/options
    csrf = _login(client)
    assert client.post("/socials/api/passkeys/register/options", headers={"X-CSRF-Token": "bad"}).status_code == 403

    r_opts = client.post("/socials/api/passkeys/register/options", headers={"X-CSRF-Token": csrf})
    assert r_opts.status_code == 200
    reg_data = r_opts.json()
    assert reg_data["options"]["rp"]["id"] == rp_id
    challenge_b64 = reg_data["options"]["challenge"]

    # 3. Synthesize a real ES256 WebAuthn registration credential (none attestation)
    priv = ec.generate_private_key(ec.SECP256R1())
    cose_pub = _make_es256_cose_key(priv.public_key())
    cred_id = b"test-passkey-cred-id-0001"
    cred_id_b64 = bytes_to_base64url(cred_id)
    aaguid = b"\x00" * 16
    rp_id_hash = hashlib.sha256(rp_id.encode("utf-8")).digest()
    flags_reg = 0x45  # UP (0x01) | UV (0x04) | AT (0x40)
    auth_data_reg = rp_id_hash + bytes([flags_reg]) + struct.pack(">I", 1) + aaguid + struct.pack(">H", len(cred_id)) + cred_id + cose_pub
    attestation_obj = cbor2.dumps({"fmt": "none", "attStmt": {}, "authData": auth_data_reg})

    # 4. Wrong origin MUST fail (and consumes challenge!)
    bad_client_data = json.dumps(
        {"type": "webauthn.create", "challenge": challenge_b64, "origin": "https://evil.example"}
    ).encode("utf-8")
    r_bad = client.post(
        "/socials/api/passkeys/register/verify",
        json={
            "challenge_id": reg_data["challenge_id"],
            "label": "Evil Origin Key",
            "credential": {
                "id": cred_id_b64,
                "rawId": cred_id_b64,
                "type": "public-key",
                "response": {
                    "clientDataJSON": bytes_to_base64url(bad_client_data),
                    "attestationObject": bytes_to_base64url(attestation_obj),
                },
            },
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r_bad.status_code == 400

    # 5. Valid registration with fresh challenge succeeds
    r_opts2 = client.post("/socials/api/passkeys/register/options", headers={"X-CSRF-Token": csrf})
    reg2 = r_opts2.json()
    good_client_data = json.dumps(
        {"type": "webauthn.create", "challenge": reg2["options"]["challenge"], "origin": origin}
    ).encode("utf-8")
    r_ok = client.post(
        "/socials/api/passkeys/register/verify",
        json={
            "challenge_id": reg2["challenge_id"],
            "label": "Laptop Key",
            "credential": {
                "id": cred_id_b64,
                "rawId": cred_id_b64,
                "type": "public-key",
                "response": {
                    "clientDataJSON": bytes_to_base64url(good_client_data),
                    "attestationObject": bytes_to_base64url(attestation_obj),
                    "transports": ["internal"],
                },
            },
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r_ok.status_code == 200
    pk_id = r_ok.json()["passkey"]["id"]

    # Replay of registration challenge MUST fail
    r_replay = client.post(
        "/socials/api/passkeys/register/verify",
        json={
            "challenge_id": reg2["challenge_id"],
            "label": "Replay Key",
            "credential": {
                "id": cred_id_b64,
                "rawId": cred_id_b64,
                "type": "public-key",
                "response": {
                    "clientDataJSON": bytes_to_base64url(good_client_data),
                    "attestationObject": bytes_to_base64url(attestation_obj),
                },
            },
        },
        headers={"X-CSRF-Token": csrf},
    )
    assert r_replay.status_code == 400

    # Passkeys management page shows the registered key
    pk_page = client.get("/socials/passkeys")
    assert pk_page.status_code == 200
    assert "Laptop Key" in pk_page.text

    # 6. Log out, confirm Passkey login button now appears on /socials/login
    client.cookies.clear()
    assert 'id="btn-passkey-login"' in client.get("/socials/login").text

    # 7. Real cryptographic Passkey login (sign_count=2 > stored 1)
    def _build_assertion(ch_b64: str, sign_count: int, orig: str = origin) -> dict:
        cdata = json.dumps({"type": "webauthn.get", "challenge": ch_b64, "origin": orig}).encode("utf-8")
        auth_data = rp_id_hash + bytes([0x05]) + struct.pack(">I", sign_count)  # UP | UV
        sig = priv.sign(auth_data + hashlib.sha256(cdata).digest(), ec.ECDSA(hashes.SHA256()))
        return {
            "id": cred_id_b64,
            "rawId": cred_id_b64,
            "type": "public-key",
            "response": {
                "clientDataJSON": bytes_to_base64url(cdata),
                "authenticatorData": bytes_to_base64url(auth_data),
                "signature": bytes_to_base64url(sig),
                "userHandle": None,
            },
        }

    l_opts = client.post("/socials/api/passkeys/login/options").json()
    assertion_2 = _build_assertion(l_opts["options"]["challenge"], sign_count=2)
    l_ok = client.post(
        "/socials/api/passkeys/login/verify",
        json={"challenge_id": l_opts["challenge_id"], "credential": assertion_2},
    )
    assert l_ok.status_code == 200
    assert l_ok.json()["redirect"] == "/socials/"
    dash = client.get("/socials/")
    assert dash.status_code == 200

    # Login challenge replay MUST fail
    client.cookies.clear()
    l_replay = client.post(
        "/socials/api/passkeys/login/verify",
        json={"challenge_id": l_opts["challenge_id"], "credential": assertion_2},
    )
    assert l_replay.status_code == 401

    # 8. Sign-count rollback (cloned authenticator: sign_count=1 <= stored 2) MUST fail!
    l_opts2 = client.post("/socials/api/passkeys/login/options").json()
    cloned = _build_assertion(l_opts2["options"]["challenge"], sign_count=1)
    l_cloned = client.post(
        "/socials/api/passkeys/login/verify",
        json={"challenge_id": l_opts2["challenge_id"], "credential": cloned},
    )
    assert l_cloned.status_code == 401

    # 9. Log back in (sign_count=3) and delete passkey with CSRF
    l_opts3 = client.post("/socials/api/passkeys/login/options").json()
    l_ok3 = client.post(
        "/socials/api/passkeys/login/verify",
        json={
            "challenge_id": l_opts3["challenge_id"],
            "credential": _build_assertion(l_opts3["options"]["challenge"], sign_count=3),
        },
    )
    assert l_ok3.status_code == 200
    page = client.get("/socials/passkeys")
    marker = 'name="csrf-token" content="'
    idx = page.text.index(marker) + len(marker)
    new_csrf = page.text[idx : page.text.index('"', idx)]

    r_del = client.post(f"/socials/api/passkeys/{pk_id}/delete", headers={"X-CSRF-Token": new_csrf})
    assert r_del.status_code == 200
    assert db.count_passkeys("admin") == 0

    # 10. Malformed credential payloads (e.g. broken extension toJSON() missing clientDataJSON)
    # MUST return 400 (register) / 401 (login), NEVER HTTP 500!
    bad_reg_opts = client.post(
        "/socials/api/passkeys/register/options",
        headers={"X-CSRF-Token": new_csrf},
    ).json()
    r_bad_reg = client.post(
        "/socials/api/passkeys/register/verify",
        headers={"X-CSRF-Token": new_csrf},
        json={
            "challenge_id": bad_reg_opts["challenge_id"],
            "credential": {
                "id": "abc",
                "rawId": "abc",
                "type": "public-key",
                "response": {},
            },
            "label": "Broken Extension",
        },
    )
    assert r_bad_reg.status_code == 400
    assert "clientDataJSON" in r_bad_reg.json()["detail"]

    # Register valid passkey again so login/options succeeds, then test malformed login payload
    reg_opts2 = client.post(
        "/socials/api/passkeys/register/options",
        headers={"X-CSRF-Token": new_csrf},
    ).json()
    good_cd2 = json.dumps(
        {"type": "webauthn.create", "challenge": reg_opts2["options"]["challenge"], "origin": origin}
    ).encode("utf-8")
    att2 = {
        "id": cred_id_b64,
        "rawId": cred_id_b64,
        "type": "public-key",
        "response": {
            "clientDataJSON": bytes_to_base64url(good_cd2),
            "attestationObject": bytes_to_base64url(attestation_obj),
        },
    }
    assert (
        client.post(
            "/socials/api/passkeys/register/verify",
            headers={"X-CSRF-Token": new_csrf},
            json={"challenge_id": reg_opts2["challenge_id"], "credential": att2, "label": "Key 2"},
        ).status_code
        == 200
    )
    bad_login_opts = client.post("/socials/api/passkeys/login/options").json()
    r_bad_login = client.post(
        "/socials/api/passkeys/login/verify",
        json={
            "challenge_id": bad_login_opts["challenge_id"],
            "credential": {
                "id": cred_id_b64,
                "rawId": cred_id_b64,
                "type": "public-key",
                "response": {"clientDataJSON": {}},
            },
        },
    )
    assert r_bad_login.status_code == 401
    assert "clientDataJSON" in r_bad_login.json()["detail"]


def test_audit_health_surfaces_poll_errors_and_manual_poll_updates_health(
    monkeypatch, sample_config, db, standard
) -> None:
    client, adapters = _make_client(monkeypatch, sample_config, db, standard)
    csrf = _login(client)
    target = sample_config.accounts[0]

    # 1. Live transport health is OK, but last poll recorded a session challenge error -> MUST render pill-warn!
    db.record_account_poll(target.id, ok=False, error="LinkedIn security challenge or logged-out page detected")
    db.record_account_poll(target.id, ok=False, error="LinkedIn security challenge or logged-out page detected")
    audit_fail = client.get("/socials/audit")
    assert audit_fail.status_code == 200
    assert "pill-warn" in audit_fail.text
    assert "LinkedIn security challenge" in audit_fail.text
    assert "(2×)" in audit_fail.text

    # 2. Manual /api/poll-now failing with adapter.last_error records failure in DB and returns error in summary!
    def _poll_err():
        adapters[target.id]._record_error("LinkedIn security challenge (messaging)")
        return []

    adapters[target.id].poll = _poll_err  # type: ignore[method-assign]
    r_err = client.post("/socials/api/poll-now", headers={"X-CSRF-Token": csrf})
    assert r_err.status_code == 200
    assert "LinkedIn security challenge (messaging)" in r_err.json()["summary"][target.id]["error"]
    st_err = db.get_account_poll_health(target.id)
    assert st_err is not None and st_err["ok"] is False and st_err["consecutive_errors"] == 3

    # 3. Once session recovers, manual /api/poll-now clears poll health back to OK and /socials/audit shows green OK!
    def _poll_ok():
        adapters[target.id]._clear_error()
        return []

    adapters[target.id].poll = _poll_ok  # type: ignore[method-assign]
    r_ok = client.post("/socials/api/poll-now", headers={"X-CSRF-Token": csrf})
    assert r_ok.status_code == 200
    assert "error" not in r_ok.json()["summary"][target.id]
    st_ok = db.get_account_poll_health(target.id)
    assert st_ok is not None and st_ok["ok"] is True and st_ok["consecutive_errors"] == 0

    audit_ok = client.get("/socials/audit")
    assert audit_ok.status_code == 200
    assert "pill-warn" not in audit_ok.text


