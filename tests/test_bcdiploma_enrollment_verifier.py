from pathlib import Path
from types import SimpleNamespace

import test_verifier_app as verifier_app
from sandbox_common import SandboxSettings


def test_enrollment_is_haip_ten_and_degree_remains_nine(monkeypatch):
    haip = [c for c in verifier_app.USE_CASES if c["profile"] == "haip"]
    assert len(haip) == 10
    assert haip[8]["presentation_configuration_id"] == "bcdiploma-degree-sd-jwt"
    assert haip[9]["presentation_configuration_id"] == "bcdiploma-enrollment-sd-jwt"
    assert haip[9]["verifier"] == "haip-verifier-2"
    captured = {}
    def post(url, **kwargs):
        captured.update(kwargs["json"])
        assert kwargs["headers"]["X-API-Key"] == "test-only"
        return SimpleNamespace(status_code=201, json=lambda: {
            "presentation_id": "enrollment-presentation",
            "qr_code_content": "openid4vp://?client_id=test",
        })
    monkeypatch.setattr(verifier_app.requests, "post", post)
    settings = SandboxSettings(target="local", hub_api_base_url="http://hub.example", api_key="test-only", secrets_path=Path("absent.json"))
    client = verifier_app.create_verifier_app(settings).test_client()
    page = client.get("/haip/10")
    assert page.status_code == 200 and b"enrolment" in page.data
    index = next(i for i, c in enumerate(verifier_app.USE_CASES) if c["presentation_configuration_id"] == "bcdiploma-enrollment-sd-jwt")
    response = client.post("/start", data={"use_case": str(index)})
    assert response.status_code == 200
    assert captured["verifier"] == "haip-verifier-2"
    assert captured["presentation_configuration_id"] == "bcdiploma-enrollment-sd-jwt"
    assert b"test-only" not in response.data
    stranger = verifier_app.create_verifier_app(settings).test_client()
    assert stranger.get("/status/enrollment-presentation").status_code == 403
