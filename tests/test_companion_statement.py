"""HTTP boundary only. The real Hub is never contacted by these tests."""

from datetime import datetime, timezone
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest

import test_issuer_app as issuer
import test_verifier_app as verifier
from deploy.check_statement_access import check
from sandbox import create_sandbox_app
from sandbox_common import SandboxSettings

NAME = "Wallet Companion — Declaration on Honour"
ISSUER = "wallet-companion-declaration"
CONFIG = "personal_declaration_sd_jwt"
PRESENTATION = "wallet-companion-personal-statement"
SELECTION = "wallet-companion-declaration:statement-pre-authorized"
SETTINGS = SandboxSettings("aws", "https://hub.example", "synthetic-sandbox-key")


def response(code, body):
    return SimpleNamespace(status_code=code, json=lambda: body)


@pytest.fixture
def client():
    return create_sandbox_app(SETTINGS).test_client()


def test_statement_links_and_localized_hub_card(client, monkeypatch):
    def metadata(settings, url):
        assert (
            url
            == f"https://hub.example/.well-known/openid-credential-issuer/issuer/{ISSUER}"
        )
        display = [
            {"locale": "en", "name": "Personal declaration"},
            {
                "locale": "fr",
                "name": "Déclaration personnelle",
                "background_image": {
                    "uri": "https://hub.example/personal-declaration-v1.webp"
                },
                "logo": {
                    "uri": "https://hub.example/complice-v1.png",
                    "alt_text": "Complice",
                },
            },
        ]
        return {
            "credential_configurations_supported": {
                CONFIG: {"credential_metadata": {"display": display}}
            }
        }

    monkeypatch.setattr(issuer, "fetch_public_json", metadata)
    monkeypatch.setattr(
        issuer.requests, "post", lambda *a, **k: pytest.fail("Unexpected session")
    )
    page = client.get("/issuer/core/17", headers={"Accept-Language": "fr"})
    assert page.status_code == 200 and NAME in page.text and SELECTION in page.text
    for value in (
        "Déclaration personnelle",
        "personal-declaration-v1.webp",
        "complice-v1.png",
        "Complice",
        "identity and all example data are fictitious",
    ):
        assert value in page.text
    assert "Transaction code:" not in page.text
    page = client.get("/verifier/haip/11")
    assert page.status_code == 200 and NAME in page.text and PRESENTATION in page.text
    assert "cannot establish whether" in page.text
    assert SETTINGS.api_key not in page.text


def test_statement_issue_utc_date_recomputed_and_fixed_claims(client, monkeypatch):
    calls = []

    def post(url, **kwargs):
        assert url == "https://hub.example/api/v1/issuances"
        assert kwargs["headers"]["X-API-Key"] == SETTINGS.api_key
        calls.append(kwargs["json"])
        return response(
            201,
            {
                "issuance_id": "example",
                "qr_code_content": "openid-credential-offer://test",
            },
        )

    monkeypatch.setattr(issuer.requests, "post", post)
    for instant in ("2026-12-31T23:59:59+00:00", "2027-01-01T00:00:00+00:00"):

        def now(tz, instant=instant):
            assert tz == timezone.utc
            return datetime.fromisoformat(instant)

        monkeypatch.setattr(issuer, "datetime", SimpleNamespace(now=now))
        page = client.post(
            "/issuer/start",
            data={
                "issuer": SELECTION,
                "tx_code": "123456",
                "declaration_kind": "sale",
                "title": "Override",
            },
        )
        assert page.status_code == 200 and SETTINGS.api_key not in page.text
    assert len(calls) == 2
    for payload, date in zip(calls, ["31/12/2026", "01/01/2027"]):
        assert payload == {
            "issuer": ISSUER,
            "expires_in": 300,
            "initiation_mode": "issuer_initiated",
            "grant_type": "urn:ietf:params:oauth:grant-type:pre-authorized_code",
            "credentials": [
                {
                    "credential_configuration_id": CONFIG,
                    "claims": {
                        "declaration_kind": "statement",
                        "title": "Declaration on Honour",
                        "author": {
                            "given_name": "Alex",
                            "family_name": "Example",
                            "identity_assurance": "wallet_verified",
                        },
                        "declaration": "I hereby declare that I have returned the keys to the owner of the apartment. "
                        "This is a fictitious sandbox example.",
                        "language": "en",
                        "declared_at": date,
                    },
                }
            ],
        }


@pytest.mark.parametrize("confirm", [False, True])
def test_statement_uses_hub_dcql_and_browser_bound_results(
    client, monkeypatch, confirm
):
    choice = next(
        c
        for c in verifier.USE_CASES
        if c["presentation_configuration_id"] == PRESENTATION
    )
    assert (choice["profile"], choice["test_number"]) == ("haip", 11)
    created = {}
    body = {
        "presentation_id": "demo",
        "status": "completed",
        "presentation_configuration_id": PRESENTATION,
        "verifier": "haip-verifier-3",
        "credentials": {
            "attestation": [
                {
                    "claims": {
                        "author": {"given_name": "Alex", "family_name": "Example"},
                        "declaration": "<script>bad()</script>",
                    }
                }
            ]
        },
    }

    def post(url, **kwargs):
        assert kwargs["headers"]["X-API-Key"] == SETTINGS.api_key
        if url.endswith("/demo/confirm"):
            assert kwargs["json"] == {"response_code": "ok"}
            return response(200, {**body, "continuation_status": "confirmed"})
        assert url == "https://hub.example/api/v1/presentations"
        created.update(kwargs["json"])
        return response(
            201,
            {
                "presentation_id": "demo",
                "qr_code_content": "openid4vp://?client_id=test",
            },
        )

    def get(url, **kwargs):
        assert url == "https://hub.example/api/v1/presentations/demo"
        assert kwargs["headers"]["X-API-Key"] == SETTINGS.api_key
        return response(200, body)

    monkeypatch.setattr(verifier.requests, "post", post)
    monkeypatch.setattr(verifier.requests, "get", get)
    page = client.post(
        "/verifier/start",
        data={
            "use_case": choice["id"],
            "verifier": "other",
            "dcql_query": "ignored",
            "application_redirect": str(int(confirm)),
        },
    )
    assert page.status_code == 200 and SETTINGS.api_key not in page.text
    assert (
        "companion-statement.js" in page.text
        and "Complete polling response" in page.text
    )
    assert "Authorization Request (JSON)" in page.text and "mdoc-details" in page.text
    assert client.get("/static/js/companion-statement.js").status_code == 200
    if confirm:
        path = urlsplit(created.pop("redirect_uri")).path + "?response_code=ok"
        callback = client.get(path)
        assert callback.status_code == 200 and "companion-statement.js" in callback.text
        assert "<script>bad()" not in callback.text and "Alex" in callback.text
        assert client.get(path).status_code == 400
    assert created == {
        "verifier": "haip-verifier-3",
        "presentation_configuration_id": PRESENTATION,
        "expires_in": 300,
    }
    assert (
        client.application.test_client().get("/verifier/status/demo").status_code == 403
    )
    result = client.get("/verifier/status/demo")
    assert result.get_json() == body and result.headers["Cache-Control"] == "no-store"


@pytest.mark.parametrize("denied", [None, "issuances", "presentations"])
def test_access_check_never_submits_a_valid_session(monkeypatch, denied):
    calls = []

    def post(self, url, **kwargs):
        route = url.rsplit("/", 1)[1]
        calls.append(route)
        assert (
            not kwargs["allow_redirects"]
            and kwargs["headers"]["X-API-Key"] == SETTINGS.api_key
        )
        if route == "issuances":
            assert kwargs["json"] == {
                "issuer": ISSUER,
                "credentials": [],
                "expires_in": -1,
            }
            error = "credentials must be a non-empty array"
        else:
            assert kwargs["json"] == {
                "verifier": "haip-verifier-3",
                "presentation_configuration_id": PRESENTATION,
                "expires_in": -1,
            }
            error = "invalid_expires_in"
        return (
            response(403, {"error": "forbidden"})
            if route == denied
            else response(400, {"error": error})
        )

    monkeypatch.setattr(issuer.requests.Session, "post", post)
    assert check(SETTINGS) is (denied is None)
    assert calls == ["issuances", "presentations"]
