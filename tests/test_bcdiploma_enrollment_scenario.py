from pathlib import Path
from types import SimpleNamespace

import test_issuer_app as issuer_app
from sandbox_common import SandboxSettings


def test_enrollment_appended_without_changing_previous_scenarios():
    haip = [s for s in issuer_app.ISSUERS if s["profile"] == "haip"]
    assert len(haip) == 20
    assert haip[16]["credentials"][0]["credential_configuration_id"] == "attestation_reussite_diplome_sd_jwt"
    assert haip[17]["credentials"][0]["credential_configuration_id"] == "attestation_reussite_diplome_mdoc"
    assert haip[18]["selection_id"] == "haip-pid-issuer-mdoc-single:eileen-collins-jp2"
    scenario = haip[19]
    assert scenario["slug"] == "haip-bcdiploma-issuer"
    assert scenario["credentials"][0]["credential_configuration_id"] == "attestation_inscription_sd_jwt"
    assert set(scenario["credentials"][0]["claims"]) == {
        "family_name", "given_name", "programme_title", "academic_year", "institution_name",
    }


def test_enrollment_page_card_and_http_payload(monkeypatch):
    captured = {}
    def post(url, **kwargs):
        captured.update(kwargs["json"])
        return SimpleNamespace(status_code=201, json=lambda: {
            "issuance_id": "enrollment-test", "qr_code_content": "openid-credential-offer://test",
        })
    monkeypatch.setattr(issuer_app.requests, "post", post)
    monkeypatch.setattr(issuer_app, "fetch_public_json", lambda *a, **k: {
        "credential_configurations_supported": {"attestation_inscription_sd_jwt": {
            "format": "dc+sd-jwt",
            "vct": "https://eudi.bcdiploma.com/vct/attestation-inscription/v1",
            "credential_metadata": {"display": [{"name": "Attestation d'inscription", "locale": "fr-FR",
                "background_image": {"uri": "https://hub.example/static/credential-cards/bcdiploma-enrollment-lille-v1.png"}}]},
        }},
    })
    settings = SandboxSettings(target="local", hub_api_base_url="http://hub.example", api_key="test-only", secrets_path=Path("absent.json"))
    client = issuer_app.create_issuer_app(settings).test_client()
    page = client.get("/haip/20")
    assert page.status_code == 200
    assert b"bcdiploma-enrollment-lille-v1.png" in page.data
    response = client.post("/start", data={"issuer": "haip-bcdiploma-issuer:enrollment-pre-authorized"})
    assert response.status_code == 200
    assert captured["issuer"] == "haip-bcdiploma-issuer"
    assert captured["grant_type"] == issuer_app.PRE_AUTHORIZED_CODE_GRANT
    assert captured["tx_code"]["value"] == "123456"
    assert captured["credentials"][0]["claims"] == issuer_app.BCDIPLOMA_ENROLLMENT_DEMO_CLAIMS
