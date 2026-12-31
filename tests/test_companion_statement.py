"""HTTP boundary only. The real Hub is never contacted by these tests."""

from datetime import datetime, timezone
from types import SimpleNamespace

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


def test_retired_haip_11_never_contacts_hub_or_reuses_form_id(client, monkeypatch):
    monkeypatch.setattr(
        verifier.requests, "post", lambda *a, **k: pytest.fail("Unexpected session")
    )
    menu = client.get("/verifier/").text
    assert PRESENTATION not in menu and "haip-verifier-3" not in menu
    assert "/verifier/haip/11" not in menu
    assert client.get("/verifier/haip/11").status_code == 404
    assert client.post("/verifier/start", data={"use_case": "21"}).status_code == 302
    for route, form_id in [("haip/10", 20), ("haip/12", 22), ("iso/1", 23), ("iso/2", 24)]:
        page = client.get("/verifier/" + route)
        assert page.status_code == 200
        assert f'name="use_case" value="{form_id}"' in page.text


@pytest.mark.parametrize("denied", [False, True])
def test_access_check_is_issuer_only(monkeypatch, denied):
    calls = []

    def post(self, url, **kwargs):
        calls.append(url)
        assert not kwargs["allow_redirects"]
        assert kwargs["headers"]["X-API-Key"] == SETTINGS.api_key
        assert kwargs["json"] == {"issuer": ISSUER, "credentials": [], "expires_in": -1}
        if denied:
            return response(403, {"error": "forbidden"})
        return response(400, {"error": "credentials must be a non-empty array"})

    monkeypatch.setattr(issuer.requests.Session, "post", post)
    assert check(SETTINGS) is not denied
    assert calls == ["https://hub.example/api/v1/issuances"]
