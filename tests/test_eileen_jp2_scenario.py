import base64
from pathlib import Path

import test_issuer_app as issuer_app


def test_eileen_variant_preserves_original_and_jp2_bytes():
    haip = [s for s in issuer_app.ISSUERS if s["profile"] == "haip"]
    original = haip[13]
    variant = haip[18]
    assert original["selection_id"] == "haip-pid-issuer-mdoc-single:offer"
    assert original["credentials"][0]["claims"]["given_name"] == "Jane"
    assert variant["selection_id"] == "haip-pid-issuer-mdoc-single:eileen-collins-jp2"
    for key in ("slug", "grant_type", "initiation_mode", "api_initiation_mode"):
        assert variant[key] == original[key]
    assert len(variant["credentials"]) == 1
    assert variant["credentials"][0]["credential_configuration_id"] == original["credentials"][0]["credential_configuration_id"]
    claims = variant["credentials"][0]["claims"]
    assert claims["family_name"] == "Collins"
    assert claims["given_name"] == "Eileen Marie"
    assert claims["birthdate"] == "1956-11-19"
    assert claims["place_of_birth"]["locality"] == "Elmira"
    assert not {"email", "phone_number", "address_street_address"}.intersection(claims)
    raw = base64.b64decode(claims["portrait"], validate=True)
    assert raw.startswith(b"\x00\x00\x00\x0cjP  \r\n\x87\n")
    assert raw == (Path(issuer_app.__file__).parent / "sandbox_data/portraits/eileen-collins.jp2").read_bytes()


def test_eileen_page_and_pre_authorized_payload(monkeypatch):
    from types import SimpleNamespace
    from sandbox_common import SandboxSettings
    captured = {}
    def post(url, **kwargs):
        captured.update(kwargs["json"])
        return SimpleNamespace(status_code=201, json=lambda: {
            "issuance_id": "eileen-test", "qr_code_content": "openid-credential-offer://test"})
    monkeypatch.setattr(issuer_app.requests, "post", post)
    monkeypatch.setattr(issuer_app, "fetch_public_json", lambda *a, **k: {})
    settings = SandboxSettings(target="local", hub_api_base_url="http://hub.example", api_key="test-only", secrets_path=Path("absent.json"))
    client = issuer_app.create_issuer_app(settings).test_client()
    haip = [s for s in issuer_app.ISSUERS if s["profile"] == "haip"]
    assert len(haip) >= 19
    assert client.get("/haip/19").status_code == 200
    assert b"Eileen Collins" in client.get("/haip/19").data
    response = client.post("/start", data={"issuer": haip[18]["selection_id"]})
    assert response.status_code == 200
    assert captured["issuer"] == "haip-pid-issuer-mdoc-single"
    assert captured["grant_type"] == issuer_app.PRE_AUTHORIZED_CODE_GRANT
    assert captured["tx_code"]["value"] == "123456"
    assert captured["credentials"] == haip[18]["credentials"]
