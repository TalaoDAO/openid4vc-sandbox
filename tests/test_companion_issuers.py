"""Contract for the eight fixed Sandbox POSTs. All HTTP is mocked."""

import copy
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

import test_issuer_app as issuer
from sandbox import create_sandbox_app
from sandbox_common import SandboxSettings

KINDS = (
    "rent_receipt",
    "sale",
    "accommodation",
    "recommendation",
    "key_receipt",
    "mandate",
    "payment_receipt",
    "object_handover",
)
LANGUAGES = ("fr", "en", "es", "de", "it", "pl", "el")
CASES = list(enumerate(KINDS, 18))
CONFIG = "personal_declaration_sd_jwt"


@pytest.fixture
def sandbox(monkeypatch):
    calls = []

    def post(url, **kwargs):
        assert url == "https://hub.example/api/v1/issuances"
        assert kwargs["headers"]["X-API-Key"] == "sandbox-test"
        calls.append(kwargs["json"])
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "issuance_id": "example",
                "qr_code_content": "openid-credential-offer://example",
            },
        )

    def now(tz):
        assert tz == timezone.utc
        return datetime(2028, 2, 29, 23, 59, tzinfo=tz)

    monkeypatch.setattr(issuer, "datetime", SimpleNamespace(now=now))
    monkeypatch.setattr(issuer.requests, "post", post)
    app = create_sandbox_app(
        SandboxSettings("aws", "https://hub.example", "sandbox-test")
    )
    return app.test_client(), calls


@pytest.mark.parametrize("number,kind", CASES)
@pytest.mark.parametrize("language", LANGUAGES)
def test_fixed_claims_and_request(sandbox, number, kind, language):
    client, calls = sandbox
    slug = "wallet-companion-" + kind.replace("_", "-")
    result = client.post(
        "/issuer/start",
        data={
            "issuer": slug,
            "language": language,
            "title": "Override",
            "tx_code": "123456",
            "declared_at": "01/01/2000",
            "valid_until": "2000-01-01",
        },
    )
    assert result.status_code == 200 and "sandbox-test" not in result.text
    (payload,) = calls
    (item,) = payload.pop("credentials")
    assert payload == {
        "issuer": slug,
        "initiation_mode": "issuer_initiated",
        "grant_type": issuer.PRE_AUTHORIZED_CODE_GRANT,
        "expires_in": 300,
    }
    assert item.keys() == {"claims", "credential_configuration_id"}
    assert item["credential_configuration_id"] == CONFIG
    claims = item["claims"]
    assert claims["declaration_kind"] == kind
    assert claims["title"] == issuer.COMPANION_EXAMPLES[kind]["titles"][language]
    assert claims["language"] == language
    assert claims["declared_at"] == "29/02/2028"
    assert claims["author"] == {
        "given_name": "Alex",
        "family_name": "Example",
        "identity_assurance": "wallet_verified",
    }
    assert claims["other_party"] == {"given_name": "Casey", "family_name": "Sample"}
    assert "Casey Sample" in claims["declaration"] and "{" not in claims["declaration"]
    if kind == "rent_receipt":
        assert "2028-01" in claims["declaration"]
    if kind == "mandate":
        assert claims["valid_from"] == "2028-02-29"
        assert claims["valid_until"] == "2028-03-29"
        assert all(
            claims[key] in claims["declaration"]
            for key in ("valid_from", "valid_until")
        )
    else:
        assert "valid_from" not in claims and "valid_until" not in claims


@pytest.mark.parametrize("number,kind", CASES)
def test_profile_card_and_rejected_inputs(number, kind, sandbox, monkeypatch):
    client, calls = sandbox
    slug = "wallet-companion-" + kind.replace("_", "-")
    titles = issuer.COMPANION_EXAMPLES[kind]["titles"]
    assert set(titles) == set(LANGUAGES)
    art = f"https://hub.example/static/credential-cards/complice-{kind}-v1.webp"

    def metadata(settings, url):
        assert (
            url
            == "https://hub.example/.well-known/openid-credential-issuer/issuer/" + slug
        )
        display = [
            {
                "locale": lang,
                "name": label,
                "background_image": {"uri": art},
                "logo": {"uri": "https://hub.example/complice-v1.png"},
            }
            for lang, label in titles.items()
        ]
        return {
            "credential_configurations_supported": {
                CONFIG: {"credential_metadata": {"display": display}}
            }
        }

    monkeypatch.setattr(issuer, "fetch_public_json", metadata)
    page = client.get(f"/issuer/core/{number}", headers={"Accept-Language": "fr-FR,fr"})
    assert (
        page.status_code == 200 and art in page.text and "complice-v1.png" in page.text
    )
    assert f'name="issuer" value="{slug}"' in page.text
    assert "fictitious" in page.text and "Transaction code:" not in page.text
    assert 'value="fr" lang="fr"' in page.text and "selected>FR" in page.text
    for language in LANGUAGES:
        assert titles[language] in page.text
    for invalid in [{"declaration_kind": "statement"}, {"language": "xx"}]:
        assert (
            client.post("/issuer/start", data={"issuer": slug, **invalid}).status_code
            == 400
        )
    entry = copy.deepcopy(
        next(s for s in issuer._validated_issuers(issuer.ISSUERS) if s["slug"] == slug)
    )
    entry["credentials"][0]["claims"]["declaration_kind"] = "statement"
    with pytest.raises(ValueError, match="Mismatched"):
        issuer._issuance_creation_credentials(entry)
    assert not calls
