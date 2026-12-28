import json
from pathlib import Path
from types import SimpleNamespace

import pytest
import test_issuer_app as issuer_app
from sandbox import create_sandbox_app
from sandbox_common import SandboxSettings

SELECTION = "wallet-companion-issuer:santa-claus-assistant-pre-authorized"
CONFIGURATION = "santa_claus_assistant_sd_jwt"


def test_previous_test_numbers_and_policies_preserved():
    previous = json.loads(
        Path(__file__).with_name("santa_previous_scenarios.json").read_text()
    )
    normalized = issuer_app._validated_issuers(issuer_app.ISSUERS)
    for profile, selections in previous.items():
        expected = dict(enumerate(selections + ([SELECTION, issuer_app.STATEMENT_SELECTION] if profile == "core" else []), 1))
        if profile == "eudi_wallet":
            expected = {}  # The entire ETSI profile has been retired.
        actual = {s["test_number"]: s["selection_id"] for s in normalized if s["profile"] == profile}
        assert actual == expected
    haip = [s for s in normalized if s["profile"] == "haip"]
    core = [s for s in normalized if s["profile"] == "core"]
    assert len(haip) == 20
    assert len(core) == 17 and core[15]["tx_code"] is None
    assert haip[19]["tx_code"]["value"] == "123456"
    assert core[15]["credentials"] == [
        {
            "credential_configuration_id": CONFIGURATION,
            "claims": {"family_name": "Example", "given_name": "Alex"},
        }
    ]


@pytest.mark.parametrize("target", ["local", "aws"])
def test_santa_page_and_pre_authorized_payload_without_tx_code(monkeypatch, target):
    captured = {}

    def post(url, **kwargs):
        captured.update(url=url, **kwargs)
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "issuance_id": "santa-test",
                "qr_code_content": "openid-credential-offer://test",
            },
        )

    monkeypatch.setattr(issuer_app.requests, "post", post)
    monkeypatch.setattr(
        issuer_app,
        "fetch_public_json",
        lambda *a, **k: {
            "credential_configurations_supported": {
                CONFIGURATION: {
                    "format": "dc+sd-jwt",
                    "credential_metadata": {
                        "display": [
                            {
                                "name": "Santa Claus Assistant",
                                "locale": "en",
                                "background_image": {
                                    "uri": "https://hub.example/static/credential-cards/santa-claus-assistant-v1.png"
                                },
                            }
                        ]
                    },
                }
            },
        },
    )
    settings = SandboxSettings(
        target=target,
        hub_api_base_url="https://hub.example",
        api_key="test-only-santa-key",
        secrets_path=Path("absent.json"),
    )
    client = create_sandbox_app(settings).test_client()
    assert client.get("/issuer/haip/21").status_code == 404
    page = client.get("/issuer/core/16")
    assert page.status_code == 200
    assert b"Santa Claus Assistant" in page.data
    assert b"santa-claus-assistant-v1.png" in page.data
    assert b"test-only-santa-key" not in page.data
    assert b"Transaction code:" not in page.data
    response = client.post("/issuer/start", data={"issuer": SELECTION})
    assert response.status_code == 200
    assert captured["url"] == "https://hub.example/api/v1/issuances"
    assert captured["headers"]["X-API-Key"] == settings.api_key
    payload = captured["json"]
    assert payload["issuer"] == "wallet-companion-issuer"
    assert payload["grant_type"] == issuer_app.PRE_AUTHORIZED_CODE_GRANT
    assert payload["initiation_mode"] == "issuer_initiated"
    assert "tx_code" not in payload and "authorization" not in payload
    assert payload["credentials"] == [
        {
            "credential_configuration_id": CONFIGURATION,
            "claims": {"family_name": "Example", "given_name": "Alex"},
        }
    ]
    assert b"test-only-santa-key" not in response.data
