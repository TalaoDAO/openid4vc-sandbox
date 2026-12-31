import re
from types import SimpleNamespace

import test_verifier_app as verifier
from sandbox import create_sandbox_app
from sandbox_common import SandboxSettings

ORIGIN = "https://sandbox.openid4vc-hub.com"
SETTINGS = SandboxSettings("aws", "https://hub.example", "private-test-key")


def test_haip_12_dc_pid_and_original_browser(monkeypatch):
    app = create_sandbox_app(SETTINGS)
    calls = []

    def hub(url, **options):
        assert options["headers"]["X-API-Key"] == SETTINGS.api_key
        calls.append((url, options["json"]))
        if url.endswith("/response"):
            return SimpleNamespace(
                status_code=200, json=lambda: {"status": "completed"}
            )
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "presentation_id": "test-pid",
                "invocation": "dc_api",
                "digital": {
                    "requests": [
                        {
                            "protocol": "openid4vp-v1-signed",
                            "data": {"request": "e30.e30.signature"},
                        }
                    ]
                },
                "expires_at": "2099-12-29T11:00:00Z",
            },
        )

    monkeypatch.setattr(verifier.requests, "post", hub)
    client = app.test_client()
    page = client.get("/verifier/haip/12").text
    assert "PID mdoc — Digital Credentials API" in page
    assert "application_redirect" not in page
    assert not calls
    form = {
        k: re.search(f'name="{k}" value="([^"]+)"', page)[1]
        for k in ("use_case", "dc_csrf")
    }
    form["invocation"] = "dc_api"
    assert client.post("/verifier/start", data=form).status_code == 403
    result = client.post("/verifier/start", data=form, headers={"Origin": ORIGIN})
    assert result.status_code == 200 and result.headers["Cache-Control"] == "no-store"
    assert calls == [
        (
            "https://hub.example/api/v1/presentations",
            {
                "invocation": "dc_api",
                "origin": ORIGIN,
                "verifier": "haip-verifier-2",
                "presentation_configuration_id": "france-identite-pid-mdoc",
                "expires_in": 300,
            },
        )
    ]
    assert SETTINGS.api_key not in result.text
    assert "Choose a Wallet" in result.text and "QR code content" not in result.text
    token = re.search(
        r'setupDigitalPresentation\("[^"]+", "[^"]+", "([^"]+)"', result.text
    )[1]
    headers = {"Origin": ORIGIN, "X-CSRF-Token": form["dc_csrf"], "X-DC-Session": token}
    route = "/verifier/dc-response"
    data = {"response": "encrypted"}
    assert app.test_client().post(route, json=data, headers=headers).status_code == 403
    for field in headers:
        assert (
            client.post(
                route, json=data, headers={**headers, field: "other"}
            ).status_code
            == 403
        )
    assert (
        client.post(
            route, json={**data, "presentation_id": "other"}, headers=headers
        ).status_code
        == 400
    )
    assert client.post(route, json=data, headers=headers).status_code == 200
    assert calls[1:] == [
        ("https://hub.example/api/v1/presentations/test-pid/response", data)
    ]


def test_old_hub_cannot_downgrade_dc_api(monkeypatch):
    app = create_sandbox_app(SETTINGS)
    client = app.test_client()
    page = client.get("/verifier/haip/2").text
    form = {
        k: re.search(f'name="{k}" value="([^"]+)"', page)[1]
        for k in ("use_case", "dc_csrf")
    }
    monkeypatch.setattr(
        verifier.requests,
        "post",
        lambda *a, **kw: SimpleNamespace(
            status_code=201,
            json=lambda: {"presentation_id": "id", "qr_code_content": "old"},
        ),
    )
    result = client.post(
        "/verifier/start",
        data={**form, "invocation": "dc_api"},
        headers={"Origin": ORIGIN},
    )
    assert result.status_code == 502 and "1.4.0" in result.text


def test_iso_and_auto_offer_only_signed_protocols(monkeypatch):
    client = create_sandbox_app(SETTINGS).test_client()
    iso = {"protocol": "org-iso-mdoc", "data": {"deviceRequest": "signed", "encryptionInfo": "info"}}
    oid = {"protocol": "openid4vp-v1-signed", "data": {"request": "e30.e30.signature"}}
    calls = []

    def hub(url, **options):
        mode = options["json"]["dc_api_protocol"]
        calls.append(mode)
        entries = [iso] if mode == "org-iso-mdoc" else [oid, iso]
        return SimpleNamespace(status_code=201, json=lambda: {
            "presentation_id": "pid", "invocation": "dc_api", "expires_at": "2099-12-29T11:00:00Z",
            "digital": {"requests": entries},
        })

    monkeypatch.setattr(verifier.requests, "post", hub)
    for number, mode in enumerate(["org-iso-mdoc", "auto"], 1):
        page = client.get(f"/verifier/iso/{number}").text
        form = {k: re.search(f'name="{k}" value="([^"]+)"', page)[1] for k in ("use_case", "dc_csrf")}
        r = client.post("/verifier/start", data={**form, "invocation": "dc_api"}, headers={"Origin": ORIGIN})
        assert r.status_code == 200 and calls[-1] == mode
        assert "org-iso-mdoc" in r.text and "openid4vp-v1-unsigned" not in r.text
        assert ("openid4vp-v1-signed" in r.text) == (mode == "auto")
        assert "QR code content" not in r.text and SETTINGS.api_key not in r.text
