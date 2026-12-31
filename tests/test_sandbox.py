from pathlib import Path
from types import SimpleNamespace

import requests

import sandbox
from sandbox_common import SandboxSettings

TEST_SETTINGS = SandboxSettings(
    target="aws",
    hub_api_base_url="https://hub.example",
    api_key="hub_live_TEST_ONLY",
    secrets_path=Path("sandbox-secrets.json"),
)


def test_home_page_selects_issuer_or_verifier_without_exposing_api_key():
    client = sandbox.create_sandbox_app(TEST_SETTINGS).test_client()
    response = client.get("/")
    logo = client.get("/static/img/talao-icon.png")

    assert response.status_code == 200
    assert response.content_type.startswith("text/html")
    assert b"Web3 Digital Wallet" in response.data
    assert b"Test digital credentials" in response.data
    assert b'href="https://www.talao.io/"' in response.data
    assert b'src="/static/img/talao-icon.png"' in response.data
    assert b'href="/issuer/"' in response.data
    assert b'href="/verifier/"' in response.data
    assert b'href="/reader/"' in response.data
    assert b'href="/bridge/?entry=sandbox"' in response.data
    assert b"hub_live_TEST_ONLY" not in response.data
    assert logo.status_code == 200
    assert logo.content_type == "image/png"


def test_reader_serves_local_assets_without_exposing_hub_files():
    client = sandbox.create_sandbox_app(TEST_SETTINGS).test_client()
    page = client.get("/reader/")
    parser = client.get("/reader/js/device-engagement.js")
    assert page.status_code == 200
    assert b"ISO 18013-5" in page.data
    assert page.headers["Cache-Control"] == "no-store"
    assert parser.status_code == 200
    assert b"field(options, 10)" in parser.data
    assert b"hub_live_TEST_ONLY" not in page.data
    assert client.get("/reader/../../secrets.json").status_code == 404


def test_both_test_menus_are_registered_under_distinct_prefixes():
    client = sandbox.create_sandbox_app(TEST_SETTINGS).test_client()

    issuer_response = client.get("/issuer/")
    verifier_response = client.get("/verifier/")

    assert issuer_response.status_code == 200
    assert b"Select an Issuer" in issuer_response.data
    assert b'action="/issuer/start"' in issuer_response.data
    assert b'href="/">\xe2\x86\x90 Home</a>' in issuer_response.data
    assert verifier_response.status_code == 200
    assert b"Select a presentation use case" in verifier_response.data
    assert b'action="/verifier/start"' in verifier_response.data
    assert b'href="/">\xe2\x86\x90 Home</a>' in verifier_response.data


def test_issuer_and_verifier_polling_urls_keep_their_prefix(monkeypatch):
    def fake_post(url, **kwargs):
        if url.endswith("/api/v1/issuances"):
            return SimpleNamespace(
                status_code=201,
                json=lambda: {
                    "issuance_id": "issuance-test-id",
                    "qr_code_content": "openid-credential-offer://test",
                },
            )
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "presentation_id": "presentation-test-id",
                "qr_code_content": "openid4vp://authorize?request_uri=test",
            },
        )

    monkeypatch.setattr(requests, "post", fake_post)
    client = sandbox.create_sandbox_app(TEST_SETTINGS).test_client()

    issuance = client.post("/issuer/start", data={"issuer": "core-por-issuer"})
    presentation = client.post("/verifier/start", data={"use_case": "0"})

    assert issuance.status_code == 200
    assert b'const statusUrl = "/issuer/status/' in issuance.data
    assert b'href="/">\xe2\x86\x90 Home</a>' in issuance.data
    assert presentation.status_code == 200
    assert b'href="/">\xe2\x86\x90 Home</a>' in presentation.data
    assert (
        b'const statusUrl="/verifier/status/presentation-test-id"' in presentation.data
    )


def test_global_health_reports_both_test_areas():
    response = sandbox.create_sandbox_app(TEST_SETTINGS).test_client().get("/health")

    assert response.status_code == 200
    assert response.content_type.startswith("application/json")
    assert response.get_json() == {
        "status": "ok",
        "target": "aws",
        "hub_api_base_url": "https://hub.example",
        "issuer_tests": "/issuer/health",
        "verifier_tests": "/verifier/health",
    }


def test_haip_wallet_callback_requires_original_browser_session(monkeypatch):
    from urllib.parse import urlsplit

    import test_verifier_app

    calls = []

    def fake_post(url, **kwargs):
        calls.append((url, kwargs))
        if url.endswith("/confirm"):
            return SimpleNamespace(
                status_code=200,
                json=lambda: {
                    "presentation_id": "expected-id",
                    "status": "completed",
                    "continuation_status": "confirmed",
                    "credentials": {"pid": []},
                },
            )
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "presentation_id": "expected-id",
                "qr_code_content": "openid4vp://test",
            },
        )

    monkeypatch.setattr(requests, "post", fake_post)
    monkeypatch.setattr(
        test_verifier_app, "_load_authorization_request_json", lambda *args: "{}"
    )
    application = sandbox.create_sandbox_app(TEST_SETTINGS)
    client = application.test_client()
    haip_id = next(case["id"] for case in test_verifier_app.USE_CASES
                   if case["profile"] == "haip")
    assert (
        client.post(
            "/verifier/start",
            data={"use_case": haip_id, "application_redirect": "1"},
            base_url="https://sandbox.example",
        ).status_code
        == 200
    )
    payload = calls[0][1]["json"]
    assert payload["redirect_uri"].startswith(
        "https://sandbox.example/verifier/callback/"
    )
    callback = urlsplit(payload["redirect_uri"]).path + "?response_code=wallet-code"
    assert (
        application.test_client()
        .get(callback, base_url="https://sandbox.example")
        .status_code
        == 400
    )
    assert len(calls) == 1  # A different browser must never submit confirmation.
    response = client.get(callback, base_url="https://sandbox.example")
    assert response.status_code == 200
    assert calls[1][0].endswith("/presentations/expected-id/confirm")
    assert calls[1][1]["json"] == {"response_code": "wallet-code"}
    assert response.headers["Cache-Control"] == "no-store"
    assert b"hub_live_TEST_ONLY" not in response.data
    assert client.get(callback, base_url="https://sandbox.example").status_code == 400


def test_number_links_select_the_original_scenario_without_starting_it(monkeypatch):
    import re

    import test_issuer_app

    monkeypatch.setattr(test_issuer_app, "fetch_public_json", lambda *args: {})

    def unexpected_post(*args, **kwargs):
        raise AssertionError("Opening a test link must not create a session")

    monkeypatch.setattr(requests, "post", unexpected_post)
    client = sandbox.create_sandbox_app(TEST_SETTINGS).test_client()
    for area, field in (("issuer", "issuer"), ("verifier", "use_case")):
        menu = client.get(f"/{area}/").get_data(as_text=True)
        panels = re.findall(r'<section class="profile-panel".*?</section>', menu, re.DOTALL)
        for panel in panels:
            forms = re.findall(r'<form .*?</form>', panel, re.DOTALL)
            for number, form in enumerate(forms, 1):
                link = re.search(r'class="test-number" href="([^"]+)"', form)[1]
                selected_id = re.search(rf'name="{field}" value="([^"]+)"', form)[1]
                response = client.get(link)
                assert response.status_code == 200
                assert response.content_type.startswith("text/html")
                page = response.get_data(as_text=True)
                assert page.count(f'action="/{area}/start"') == 1
                assert f'name="{field}" value="{selected_id}"' in page
                test_number = re.search(r'data-test-number="(\d+)"', form)[1]
                assert f'data-test-number="{test_number}"' in page
                assert TEST_SETTINGS.api_key not in page
                if link == "/verifier/haip/12":
                    assert 'name="invocation" value="dc_api"' in page
                    assert 'name="application_redirect"' not in page
                elif area == "verifier" and "/haip/" in link:
                    assert 'name="application_redirect" value="1">' in page


def test_number_links_reject_unknown_profiles_and_numbers():
    client = sandbox.create_sandbox_app(TEST_SETTINGS).test_client()
    for area in ("issuer", "verifier"):
        for suffix in ("unknown/1", "core/0", "core/999", "core/-1", "core/abc"):
            assert client.get(f"/{area}/{suffix}").status_code == 404


def test_retired_eudi_links_and_stale_forms_do_not_contact_hub(monkeypatch):
    import test_issuer_app

    def reject(*args, **kwargs):
        raise AssertionError("Retired scenarios cannot contact the Hub")

    monkeypatch.setattr(requests, "post", reject)
    monkeypatch.setattr(test_issuer_app, "fetch_public_json", reject)
    client = sandbox.create_sandbox_app(TEST_SETTINGS).test_client()
    for area, count in (("issuer", 7), ("verifier", 4)):
        for number in range(1, count + 1):
            assert client.get(f"/{area}/eudi_wallet/{number}").status_code == 404
    import json
    selections = json.loads(Path(__file__).with_name("santa_previous_scenarios.json").read_text())
    for selection in selections["eudi_wallet"]:
        assert client.post("/issuer/start", data={"issuer": selection}).status_code == 302
    for stale_id in range(5, 9):
        assert client.post("/verifier/start", data={"use_case": str(stale_id)}).status_code == 302

    urls = []
    monkeypatch.setattr(test_issuer_app, "fetch_public_json", lambda _, url: urls.append(url) or {})
    for path in ("/", "/issuer/", "/verifier/", "/issuer/health", "/verifier/health"):
        response = client.get(path)
        assert response.status_code == 200
        assert b"ETSI (EUDI Wallet)" not in response.data
        assert b"eudi_wallet" not in response.data
    assert all("/issuer/eudi-" not in url for url in urls)
    assert b'eudi-verifier' not in client.get("/verifier/").data
    assert b'name="use_case" value="9"' in client.get("/verifier/core/3").data
