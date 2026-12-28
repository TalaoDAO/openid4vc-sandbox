import base64
import json
import re
from html import unescape
from pathlib import Path
from types import SimpleNamespace

import pytest

import test_verifier_app as test_app
from sandbox_common import SandboxSettings

TEST_SETTINGS = SandboxSettings(
    target="local",
    hub_api_base_url="http://hub.example",
    api_key="hub_live_TEST_ONLY",
    secrets_path=Path("sandbox-secrets.json"),
)


def test_verifier_test_client_starts_with_use_case_menu():
    response = test_app.create_verifier_app(TEST_SETTINGS).test_client().get("/")

    assert response.status_code == 200
    assert b"Select a presentation use case" in response.data
    assert b"Proof of residence" in response.data
    assert b"European PID" in response.data
    assert b"EUDI PID mdoc" in response.data
    assert b"eudi-pid-mdoc" in response.data
    assert b"Generate QR Code" in response.data
    assert response.data.count(b'<button class="profile-tab') == 4
    assert response.data.count(b'role="tabpanel"') == 4
    assert response.data.count(b"No Verifier configured yet.") == 0
    page = response.get_data(as_text=True)
    for panel in re.findall(
        r'<section class="profile-panel".*?</section>', page, flags=re.DOTALL
    ):
        numbers = re.findall(r'data-test-number="(\d+)"', panel)
        if 'data-profile="eudi_wallet"' in panel:
            assert numbers == ["2", "3", "4"]
        else:
            assert numbers == [str(number) for number in range(1, len(numbers) + 1)]


def test_verifier_menu_displays_an_error_once_and_removes_it_from_the_url():
    response = test_app.create_verifier_app(TEST_SETTINGS).test_client().get(
        "/?error=Unknown+or+disabled+verifier"
    )

    page = response.get_data(as_text=True)

    assert "Unknown or disabled verifier" in page
    assert "currentUrl.searchParams.delete('error')" in page


def test_haip_combined_mdoc_case_is_number_six_and_uses_http_api(monkeypatch):
    captured = {}

    def post(url, **kwargs):
        captured.update(url=url, payload=kwargs["json"])
        return SimpleNamespace(status_code=201, json=lambda: {
            "presentation_id": "combined", "qr_code_content": "haip-vp://?request_uri=test",
        })

    monkeypatch.setattr(test_app.requests, "post", post)
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    page = client.get("/haip/6")
    assert page.status_code == 200
    assert b"pid-mdoc-and-mdl" in page.data
    case = next(c for c in test_app.USE_CASES
                if c["presentation_configuration_id"] == "pid-mdoc-and-mdl")
    response = client.post("/start", data={"use_case": case["id"]})
    assert response.status_code == 200
    assert captured == {
        "url": "http://hub.example/api/v1/presentations",
        "payload": {"verifier": "haip-verifier-2",
                    "presentation_configuration_id": "pid-mdoc-and-mdl", "expires_in": 300},
    }


def test_haip_combined_sd_jwt_case_is_number_seven_and_uses_http_api(monkeypatch):
    captured = {}

    def post(url, **kwargs):
        captured.update(url=url, payload=kwargs["json"])
        return SimpleNamespace(status_code=201, json=lambda: {
            "presentation_id": "combined", "qr_code_content": "haip-vp://?request_uri=test",
        })

    monkeypatch.setattr(test_app.requests, "post", post)
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    page = client.get("/haip/7")
    assert page.status_code == 200
    assert b"pid-sd-jwt-and-proof-of-residence" in page.data
    case = next(c for c in test_app.USE_CASES
                if c["presentation_configuration_id"] == "pid-sd-jwt-and-proof-of-residence")
    response = client.post("/start", data={"use_case": case["id"]})
    assert response.status_code == 200
    assert captured == {
        "url": "http://hub.example/api/v1/presentations",
        "payload": {"verifier": "haip-verifier-2",
                    "presentation_configuration_id": "pid-sd-jwt-and-proof-of-residence", "expires_in": 300},
    }


@pytest.mark.parametrize('profile,eu_number', [('core', 6), ('haip', 5)])
def test_eu_pid_mdoc_remains_without_france_identite(profile, eu_number):
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    menu = client.get('/').get_data(as_text=True)
    assert 'France Identité' not in menu
    assert 'france-identite' not in menu
    response = client.get(f'/{profile}/{eu_number}')
    assert response.status_code == 200
    assert b'eu-pid-mdoc' in response.data


def test_verifier_menu_groups_use_cases_into_four_visible_profile_tabs():
    use_cases = (
        {
            "name": "CORE presentation",
            "profile": "core",
            "verifier": "core-verifier",
            "presentation_configuration_id": "core-pid",
        },
        {
            "name": "HAIP presentation",
            "profile": "haip",
            "verifier": "haip-verifier",
            "presentation_configuration_id": "haip-pid",
        },
        {
            "name": "EUDI presentation",
            "profile": "eudi_wallet",
            "verifier": "eudi-verifier",
            "presentation_configuration_id": "eudi-pid",
        },
        {
            "name": "DIIP presentation",
            "profile": "diip_v5",
            "verifier": "diip-verifier",
            "presentation_configuration_id": "diip-pid",
        },
    )
    response = test_app.create_verifier_app(
        TEST_SETTINGS, use_cases
    ).test_client().get("/")
    page = response.get_data(as_text=True)

    assert page.count('<button class="profile-tab') == 4
    assert page.count('role="tabpanel"') == 4
    assert 'id="verifier-tab-core"' in page
    assert 'id="verifier-panel-core"' in page
    assert 'id="verifier-panel-haip" role="tabpanel"' in page
    core_column = page.index('data-profile="core"')
    haip_column = page.index('data-profile="haip"')
    eudi_column = page.index('data-profile="eudi_wallet"')
    assert 'data-profile="diip_v5"' in page
    assert core_column < page.index("core-verifier") < haip_column
    assert haip_column < page.index("haip-verifier") < eudi_column
    assert eudi_column < page.index("eudi-verifier")
    assert "diip-verifier" in page
    assert re.findall(r'data-test-number="(\d+)"', page) == ["1", "1", "1", "1"]


def test_verifier_profile_defaults_to_core_and_rejects_unknown_values():
    use_case = {
        "name": "Presentation",
        "verifier": "verifier",
        "presentation_configuration_id": "configuration",
    }

    normalized = test_app._validated_use_cases((use_case,))[0]
    assert normalized["profile"] == "core"

    try:
        test_app._validated_use_cases((use_case | {"profile": "unknown"},))
    except RuntimeError as error:
        assert "unsupported profile 'unknown'" in str(error)
    else:
        raise AssertionError("An unsupported Verifier profile must be rejected")


@pytest.mark.parametrize("configuration_id", ["proof-of-residence", "age-verification"])
def test_selected_use_case_calls_presentation_api(monkeypatch, configuration_id):
    use_case = next(case["id"] for case in test_app.USE_CASES
                    if case["profile"] == "core" and case["presentation_configuration_id"] == configuration_id)
    captured = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "presentation_id": "presentation-test-id",
                "qr_code_content": "openid4vp://authorize?request_uri=test",
            },
        )

    monkeypatch.setattr(test_app.requests, "post", fake_post)
    response = (
        test_app.create_verifier_app(TEST_SETTINGS)
        .test_client()
        .post("/start", data={"use_case": use_case})
    )

    assert response.status_code == 200
    assert captured["url"].endswith("/api/v1/presentations")
    assert captured["headers"]["X-API-Key"] == "hub_live_TEST_ONLY"
    assert captured["json"] == {
        "verifier": "age-verifier" if configuration_id == "age-verification" else "core-verifier",
        "presentation_configuration_id": configuration_id,
        "expires_in": 300,
    }
    assert b"Data received and verified" in response.data
    assert b"Complete polling response" in response.data
    assert b'id="qr-card"' in response.data
    assert b'["response_received","completed","failed"].includes(status)' in (
        response.data
    )
    assert b'document.getElementById("qr-card").hidden=true' in response.data


def test_eudi_pid_mdoc_use_case_calls_verifier_two(monkeypatch):
    captured = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "presentation_id": "presentation-eudi-pid-mdoc",
                "qr_code_content": "openid4vp://authorize?request_uri=test",
            },
        )

    monkeypatch.setattr(test_app.requests, "post", fake_post)
    app = test_app.create_verifier_app(TEST_SETTINGS)
    use_case_id = next(
        item["id"]
        for item in test_app.USE_CASES
        if item["presentation_configuration_id"] == "eudi-pid-mdoc"
    )

    response = app.test_client().post("/start", data={"use_case": use_case_id})

    assert response.status_code == 200
    assert captured["url"].endswith("/api/v1/presentations")
    assert captured["json"] == {
        "verifier": "verifier-2",
        "presentation_configuration_id": "eudi-pid-mdoc",
        "expires_in": 300,
    }
    assert b"EUDI PID mdoc" in response.data


def test_presentation_page_displays_decoded_authorization_request(monkeypatch):
    captured_get = {}

    def encoded(value):
        raw = json.dumps(value, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    compact = ".".join(
        (
            encoded({"alg": "ES256", "typ": "oauth-authz-req+jwt"}),
            encoded(
                {
                    "client_id": "x509_hash:test",
                    "response_type": "vp_token",
                    "dcql_query": {"credentials": []},
                }
            ),
            "test-signature",
        )
    )

    def fake_post(url, **kwargs):
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "presentation_id": "presentation-test-id",
                "qr_code_content": (
                    "openid4vp://authorize?client_id=test&"
                    "request_uri=https%3A%2F%2Fverifier.example%2Fverifier%2Ftest%2F"
                    "request%2Fhandle&request_uri_method=get"
                ),
            },
        )

    def fake_get(url, **kwargs):
        captured_get["url"] = url
        captured_get.update(kwargs)
        return SimpleNamespace(status_code=200, text=compact)

    monkeypatch.setattr(test_app.requests, "post", fake_post)
    monkeypatch.setattr(test_app.requests, "get", fake_get)
    response = (
        test_app.create_verifier_app(TEST_SETTINGS)
        .test_client()
        .post("/start", data={"use_case": "0"})
    )

    page = unescape(response.get_data(as_text=True))
    assert response.status_code == 200
    assert "Authorization Request (JSON)" in page
    assert '"protected_header": {' in page
    assert '"typ": "oauth-authz-req+jwt"' in page
    assert '"dcql_query": {' in page
    assert captured_get["url"] == "http://hub.example/verifier/test/request/handle"
    assert "X-API-Key" not in captured_get["headers"]


def test_presentation_page_posts_request_object_when_qr_selects_post(monkeypatch):
    captured_post = {}

    def encoded(value):
        raw = json.dumps(value, separators=(",", ":")).encode()
        return base64.urlsafe_b64encode(raw).rstrip(b"=").decode()

    compact = ".".join(
        (
            encoded({"alg": "ES256", "typ": "oauth-authz-req+jwt"}),
            encoded({"client_id": "x509_hash:test", "response_type": "vp_token"}),
            "test-signature",
        )
    )

    def fake_create(url, **kwargs):
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "presentation_id": "presentation-test-id",
                "qr_code_content": (
                    "openid4vp://authorize?request_uri=https%3A%2F%2Fverifier.example%2F"
                    "verifier%2Ftest%2Frequest%2Fhandle&request_uri_method=post"
                ),
            },
        )

    def fake_post(_settings, url, **kwargs):
        captured_post["url"] = url
        captured_post.update(kwargs)
        return compact

    monkeypatch.setattr(test_app.requests, "post", fake_create)
    monkeypatch.setattr(test_app, "fetch_public_text_post", fake_post)
    response = (
        test_app.create_verifier_app(TEST_SETTINGS)
        .test_client()
        .post("/start", data={"use_case": "0"})
    )

    page = unescape(response.get_data(as_text=True))
    assert response.status_code == 200
    assert "Authorization Request (JSON)" in page
    assert captured_post["url"] == "https://verifier.example/verifier/test/request/handle"
    assert captured_post["accept"] == "application/oauth-authz-req+jwt"


def test_status_polling_keeps_api_key_server_side(monkeypatch):
    captured = {}

    def fake_get(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return SimpleNamespace(
            status_code=200,
            json=lambda: {
                "presentation_id": "presentation-test-id",
                "status": "completed",
                "credentials": {"proof": [{"claims": {"country": "GR"}}]},
                "verification": {"status": "valid"},
            },
        )

    monkeypatch.setattr(test_app.requests, "get", fake_get)
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    with client.session_transaction() as browser_session:
        browser_session["presentation_access"] = ["presentation-test-id"]
    response = client.get("/status/presentation-test-id")

    assert response.status_code == 200
    assert captured["url"].endswith("/api/v1/presentations/presentation-test-id")
    assert captured["headers"]["X-API-Key"] == "hub_live_TEST_ONLY"
    assert response.get_json()["credentials"]["proof"][0]["claims"]["country"] == "GR"


def test_verifier_use_cases_are_limited_to_twenty_three():
    values = tuple(
        {
            "name": f"Use case {index}",
            "verifier": "verifier",
            "presentation_configuration_id": f"configuration-{index}",
        }
        for index in range(24)
    )

    try:
        test_app._validated_use_cases(values)
    except RuntimeError as error:
        assert str(error) == "Configure between one and twenty-three Verifier use cases"
    else:
        raise AssertionError("A twenty-fourth Verifier use case must be rejected")


@pytest.mark.parametrize(
    ("headers", "smartphone"),
    [
        ({"User-Agent": "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X)"}, True),
        ({"User-Agent": "Mozilla/5.0 (Linux; Android 14) Mobile"}, True),
        ({"Sec-CH-UA-Mobile": "?1"}, True),
        ({"User-Agent": "Mozilla/5.0 (X11; Linux x86_64)"}, False),
        ({"User-Agent": "Mozilla/5.0 (iPad; CPU OS 18_0 like Mac OS X)"}, False),
        ({"User-Agent": "Mozilla/5.0 (Linux; Android 14)"}, False),
        ({"User-Agent": "iPhone", "Sec-CH-UA-Mobile": "?0"}, False),
    ],
)
def test_verifier_wallet_invocation_matches_browser_device(monkeypatch, headers, smartphone):
    invocation = "openid4vp://authorize?request_uri=test"
    monkeypatch.setattr(
        test_app.requests,
        "post",
        lambda *args, **kwargs: SimpleNamespace(
            status_code=201,
            json=lambda: {"presentation_id": "device-test", "qr_code_content": invocation},
        ),
    )
    monkeypatch.setattr(test_app, "_load_authorization_request_json", lambda *args: "{}")
    qr_calls = []

    def fake_qr(content):
        qr_calls.append(content)
        return "data:image/png;base64,TEST"

    monkeypatch.setattr(test_app, "qr_data_uri", fake_qr)
    response = test_app.create_verifier_app(TEST_SETTINGS).test_client().post(
        "/start", data={"use_case": "0"}, headers=headers
    )
    assert response.status_code == 200
    page = response.get_data(as_text=True)
    assert ('id="wallet-deep-link"' in page) == smartphone
    assert ('alt="OIDC4VP Wallet invocation QR code"' in page) != smartphone
    assert qr_calls == ([] if smartphone else [invocation])
    if smartphone:
        assert f'href="{invocation}">Open in Wallet</a>' in page
    assert TEST_SETTINGS.api_key not in page


def test_mobile_verifier_menu_and_numbered_page_open_wallet():
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    for path in ("/", "/haip/3"):
        mobile = client.get(path, headers={"User-Agent": "iPhone"})
        assert mobile.status_code == 200
        assert b"Open in Wallet" in mobile.data
        assert b"Generate QR Code" not in mobile.data
        assert b'name="open_wallet" value="1"' in mobile.data
        assert b'name="application_redirect" value="1">' in mobile.data
        desktop = client.get(path)
        assert b"Generate QR Code" in desktop.data
        assert b'name="open_wallet"' not in desktop.data


def test_mobile_verifier_menu_launches_exact_wallet_invocation(monkeypatch):
    invocation = "openid4vp://authorize?request_uri=https%3A%2F%2Fhub.example%2Frequest%2F123"
    monkeypatch.setattr(
        test_app.requests,
        "post",
        lambda *args, **kwargs: SimpleNamespace(
            status_code=201,
            json=lambda: {"presentation_id": "mobile-launch", "qr_code_content": invocation},
        ),
    )
    monkeypatch.setattr(test_app, "_load_authorization_request_json", lambda *args: "{}")
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    launch = b'window.location.href = document.getElementById("wallet-deep-link").href;'
    for headers, mobile in (({"User-Agent": "iPhone"}, True), ({}, False)):
        response = client.post(
            "/start", data={"use_case": "0", "open_wallet": "1"}, headers=headers
        )
        assert response.status_code == 200
        assert (launch in response.data) == mobile
        if mobile:
            assert f'href="{invocation}">Open in Wallet</a>'.encode() in response.data
            assert b'alt="OIDC4VP Wallet invocation QR code"' not in response.data


def test_unsigned_request_preview_reads_url_parameters_without_network(monkeypatch):
    import json
    from urllib.parse import urlencode

    def unexpected_fetch(*args, **kwargs):
        raise AssertionError('Unsigned requests must not fetch a Request Object')

    monkeypatch.setattr(test_app, 'fetch_public_text', unexpected_fetch)
    query = {'credentials': [{'id': 'age', 'format': 'mso_mdoc'}]}
    uri = 'av://?' + urlencode({
        'client_id': 'redirect_uri:https://hub.example/response/opaque',
        'response_mode': 'direct_post', 'nonce': 'test-nonce',
        'dcql_query': json.dumps(query),
    })
    preview = json.loads(test_app._load_authorization_request_json(TEST_SETTINGS, uri))
    assert preview['dcql_query'] == query
    assert preview['nonce'] == 'test-nonce'


def test_presentation_page_shows_decoded_transaction_data_safely(monkeypatch):
    transaction = {"type": "https://cloudsignatureconsortium.org/2025/qes-approval",
                   "documentInfos": [{"label": "Documento de prueba </pre><script>bad()</script>"}],
                   "credential_ids": ["qes_attestation"]}
    encoded = base64.urlsafe_b64encode(json.dumps(transaction).encode()).rstrip(b"=").decode()
    original = json.dumps({"payload": {"transaction_data": [encoded]}})
    monkeypatch.setattr(test_app, "_load_authorization_request_json", lambda *args: original)
    monkeypatch.setattr(test_app.requests, "post", lambda *args, **kwargs: SimpleNamespace(
        status_code=201, json=lambda: {"presentation_id": "qes-preview", "qr_code_content": "haip-vp://?request_uri=https://hub.example/request"}))
    page = test_app.create_verifier_app(TEST_SETTINGS).test_client().post("/start", data={"use_case": "0"}).get_data(as_text=True)
    assert '<details class="protocol-json"><summary>Transaction data (decoded)</summary>' in page
    assert 'id="transaction-data-json"' in page
    assert "Documento de prueba" in page
    assert "&lt;script&gt;bad()&lt;/script&gt;" in page
    assert "<script>bad()</script>" not in page
    assert encoded in page  # The original encoded request remains available.


@pytest.mark.parametrize("signed", [True, False])
def test_transaction_preview_supports_signed_and_unsigned_requests(signed):
    transaction = {"numSignatures": 1, "locations": ["https://example.com/csc"]}
    encoded = base64.urlsafe_b64encode(json.dumps(transaction).encode()).rstrip(b"=").decode()
    payload = {"transaction_data": [encoded]}
    document = {"payload": payload} if signed else payload
    assert json.loads(test_app._decoded_transaction_data_json(json.dumps(document))) == [transaction]
    assert test_app._decoded_transaction_data_json('{"payload": {"nonce": "test"}}') is None
    malformed = test_app._decoded_transaction_data_json('{"payload": {"transaction_data": ["!!"]}}')
    assert json.loads(malformed)["error"] == "Transaction data preview unavailable"


def test_etsi_menu_calls_remaining_verifiers_with_their_unique_presentations(monkeypatch):
    etsi = [case for case in test_app.USE_CASES if case["profile"] == "eudi_wallet"]
    assert [(case["verifier"], case["presentation_configuration_id"]) for case in etsi] == [
        ("verifier-2", "eudi-pid-mdoc"),
        ("verifier-3", "eudi-pid-mdoc"),
        ("verifier-4", "eudi-pid-mdoc"),
    ]
    assert [case["id"] for case in etsi] == ["6", "7", "8"]
    captured = []
    def post(url, **kwargs):
        captured.append(kwargs["json"])
        return SimpleNamespace(status_code=201, json=lambda: {
            "presentation_id": "eaa", "qr_code_content": "eu-eaap://?request_uri=test"})
    monkeypatch.setattr(test_app.requests, "post", post)
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    for case in etsi:
        response = client.post("/start", data={"use_case": case["id"]})
        assert response.status_code == 200
        assert captured[-1]["verifier"] == case["verifier"]
        assert captured[-1]["presentation_configuration_id"] == case["presentation_configuration_id"]
    assert client.get("/eudi_wallet/5").status_code == 404


@pytest.mark.parametrize('profile,verifier', [
    ('core', 'core-verifier'),
    ('haip', 'haip-verifier-2'),
])
def test_driving_licence_calls_existing_application_api(monkeypatch, profile, verifier):
    case = next(item for item in test_app.USE_CASES
                if item['profile'] == profile
                and item['presentation_configuration_id'] == 'driving-licence')
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(kwargs['json'])
        return SimpleNamespace(status_code=201, json=lambda: {
            'presentation_id': 'mdl-presentation',
            'qr_code_content': 'openid4vp://authorize?request_uri=test',
        })

    monkeypatch.setattr(test_app.requests, 'post', fake_post)
    response = test_app.create_verifier_app(TEST_SETTINGS).test_client().post(
        '/start', data={'use_case': case['id']},
    )
    assert response.status_code == 200
    assert captured == {'verifier': verifier,
                        'presentation_configuration_id': 'driving-licence', 'expires_in': 300}
    assert b'id="mdoc-details"' in response.data
    assert b'item.mdoc' in response.data
    assert b'item.sd_jwt' in response.data
    assert b'Credential validation details' in response.data
    assert b'Certificate revocation is not checked' in response.data


def test_mdoc_polling_preserves_all_normalized_diagnostics(monkeypatch):
    payload = {'status': 'completed', 'credentials': {'mdl': [{
        'format': 'mso_mdoc', 'doctype': 'org.iso.18013.5.1.mDL',
        'claims': {'org.iso.18013.5.1': {'family_name': 'Doe'}},
        'verification': {'issuer_signature': 'valid'},
        'mdoc': {'certificate_chain': [{'subject': 'CN=Document Signer'}],
                 'validity_info': {'validUntil': '2030-01-01T00:00:00Z'},
                 'certificate_revocation_checked': False},
    }]}}
    monkeypatch.setattr(test_app.requests, 'get', lambda *args, **kwargs:
                        SimpleNamespace(status_code=200, json=lambda: payload))
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    with client.session_transaction() as browser_session:
        browser_session['presentation_access'] = ['mdl-presentation']
    response = client.get('/status/mdl-presentation')
    assert response.status_code == 200
    assert response.get_json() == payload
    assert response.headers['Cache-Control'] == 'no-store'


def test_greek_pid_presentation_sends_core_configuration(monkeypatch):
    captured = {}
    def fake_post(url, **kwargs):
        captured.update(kwargs['json'])
        return SimpleNamespace(status_code=201, json=lambda: {
            'presentation_id': 'greek-presentation',
            'qr_code_content': 'openid4vp://authorize?request_uri=test',
        })
    monkeypatch.setattr(test_app.requests, 'post', fake_post)
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    response = client.get('/core/5')
    assert response.status_code == 200
    assert b'Greek PID SD-JWT' in response.data
    case = next(item for item in test_app.USE_CASES
                if item['presentation_configuration_id'] == 'greek-pid-sd-jwt')
    response = client.post('/start', data={'use_case': case['id']})
    assert response.status_code == 200
    assert captured == {'verifier': 'core-verifier',
                        'presentation_configuration_id': 'greek-pid-sd-jwt', 'expires_in': 300}


def test_sd_jwt_polling_preserves_normalized_diagnostics(monkeypatch):
    payload = {'status': 'completed', 'credentials': {'pid': [{
        'format': 'dc+sd-jwt', 'claims': {'family_name': 'Doe'},
        'sd_jwt': {'issuer_signing_algorithm': 'ES256', 'certificate_chain': [],
                   'validity_info': {'exp': 1900000000},
                   'certificate_revocation_checked': False},
    }]}}
    monkeypatch.setattr(test_app.requests, 'get', lambda *args, **kwargs:
                        SimpleNamespace(status_code=200, json=lambda: payload))
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    with client.session_transaction() as browser_session:
        browser_session['presentation_access'] = ['sd-jwt-presentation']
    response = client.get('/status/sd-jwt-presentation')
    assert response.status_code == 200
    assert response.get_json() == payload
    assert response.headers['Cache-Control'] == 'no-store'


@pytest.mark.parametrize('api_status', [201, 403])
def test_diip_employee_badge_tab_uses_http_and_preserves_ownership(monkeypatch, api_status):
    captured = {}

    def post(url, **kwargs):
        captured.update(url=url, **kwargs)
        body = ({'presentation_id': 'employee-test', 'qr_code_content': 'openid4vp://test'}
                if api_status == 201 else {'error': 'forbidden'})
        return SimpleNamespace(status_code=api_status, json=lambda: body)

    monkeypatch.setattr(test_app.requests, 'post', post)
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    page = client.get('/').get_data(as_text=True)
    assert 'DIIP v5' in page
    assert 'diip-employee-verifier' in page
    assert b'Employee badge EAA' in client.get('/diip_v5/1').data
    case = next(c for c in test_app.USE_CASES if c['profile'] == 'diip_v5')
    response = client.post('/start', data={'use_case': case['id']})
    assert captured['url'] == 'http://hub.example/api/v1/presentations'
    assert captured['json'] == {'verifier': 'diip-employee-verifier',
                                'presentation_configuration_id': 'employee-sd-jwt', 'expires_in': 300}
    assert response.status_code == (200 if api_status == 201 else 302)
    assert TEST_SETTINGS.api_key.encode() not in response.data


def test_no_claims_haip_card_uses_dedicated_verifier(monkeypatch):
    captured = []
    def post(url, **kwargs):
        captured.append(kwargs['json'])
        return SimpleNamespace(status_code=201, json=lambda: {
            'presentation_id': 'no-claims', 'qr_code_content': 'haip-vp://test'})
    monkeypatch.setattr(test_app.requests, 'post', post)
    monkeypatch.setattr(test_app, '_load_authorization_request_json', lambda *args: '{}')
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    page = client.get('/haip/8')
    assert page.status_code == 200
    assert b'pid-mdoc-no-claims' in page.data
    case_id = re.search(rb'name="use_case" value="(\d+)"', page.data)[1].decode()
    response = client.post('/start', data={'use_case': case_id})
    assert response.status_code == 200
    assert captured == [{'verifier': 'haip-pid-no-claims',
        'presentation_configuration_id': 'pid-mdoc-no-claims', 'expires_in': 300}]


@pytest.mark.parametrize("api_status", [201, 403])
def test_bcdiploma_is_haip_nine_using_existing_verifier_two(monkeypatch, api_status):
    captured = []

    def post(url, **kwargs):
        captured.append((url, kwargs))
        body = ({"presentation_id": "diploma-test", "qr_code_content": "haip-vp://test"}
                if api_status == 201 else {"error": "forbidden"})
        return SimpleNamespace(status_code=api_status, json=lambda: body)

    monkeypatch.setattr(test_app.requests, "post", post)
    monkeypatch.setattr(test_app, "_load_authorization_request_json", lambda *args: "{}")
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    page = client.get("/haip/9")
    assert page.status_code == 200
    assert b"BCdiploma" in page.data
    assert b"bcdiploma-degree-sd-jwt" in page.data
    case_id = re.search(rb'name="use_case" value="(\d+)"', page.data)[1].decode()
    response = client.post("/start", data={"use_case": case_id})
    assert len(captured) == 1
    url, kwargs = captured[0]
    assert url == "http://hub.example/api/v1/presentations"
    assert kwargs["headers"]["X-API-Key"] == TEST_SETTINGS.api_key
    assert kwargs["json"] == {
        "verifier": "haip-verifier-2",
        "presentation_configuration_id": "bcdiploma-degree-sd-jwt",
        "expires_in": 300,
    }
    assert response.status_code == (200 if api_status == 201 else 302)
    if api_status == 403:
        assert "forbidden" in client.get(response.location).get_data(as_text=True)
    assert b"pid-mdoc-no-claims" in client.get("/haip/8").data


def portrait_result(format='PNG', kind='mso_mdoc'):
    from io import BytesIO
    from PIL import Image
    output = BytesIO()
    Image.new('RGB', (40, 60), (50, 90, 130)).save(output, format=format)
    raw = output.getvalue()
    value = base64.urlsafe_b64encode(raw).decode().rstrip('=')
    claims = ({'org.iso.18013.5.1': {'portrait': value}} if kind == 'mso_mdoc'
              else {'picture': 'data:image/jpeg;base64,' + value})
    return raw, {'status': 'completed', 'credentials': {'pid': [{'format': kind, 'claims': claims}]}}


@pytest.mark.parametrize('format', ['PNG', 'JPEG', 'JPEG2000', 'WEBP'])
@pytest.mark.parametrize('kind', ['mso_mdoc', 'dc+sd-jwt'])
def test_verifier_portrait_preview_formats_and_metadata(monkeypatch, format, kind):
    from io import BytesIO
    from PIL import Image
    raw, payload = portrait_result(format, kind)
    calls = []
    def get(url, **kwargs):
        calls.append((url, kwargs))
        return SimpleNamespace(status_code=200, json=lambda: payload)
    monkeypatch.setattr(test_app.requests, 'get', get)
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    with client.session_transaction() as browser:
        browser['presentation_access'] = ['portrait-session']
    response = client.get('/portraits/portrait-session')
    assert response.status_code == 200
    assert response.headers['Cache-Control'] == 'no-store'
    portrait = response.get_json()['portraits'][0]
    assert portrait['format'] == format
    assert (portrait['width'], portrait['height'], portrait['bytes']) == (40, 60, len(raw))
    assert portrait['converted'] == (format == 'JPEG2000')
    with Image.open(BytesIO(base64.b64decode(portrait['src'].split(',', 1)[1]))) as image:
        assert image.size == (40, 60)
        assert image.format == ('PNG' if format == 'JPEG2000' else format)
    assert calls[0][0] == 'http://hub.example/api/v1/presentations/portrait-session'
    assert calls[0][1]['headers']['X-API-Key'] == TEST_SETTINGS.api_key
    # The ordinary API polling JSON is preserved, including the original image string.
    assert client.get('/status/portrait-session').get_json() == payload
    assert TEST_SETTINGS.api_key not in response.text


def test_verifier_portrait_requires_original_browser(monkeypatch):
    def forbidden(*args, **kwargs):
        raise AssertionError('No Hub call allowed without browser ownership')
    monkeypatch.setattr(test_app.requests, 'get', forbidden)
    response = test_app.create_verifier_app(TEST_SETTINGS).test_client().get('/portraits/other-session')
    assert response.status_code == 403
    assert response.headers['Cache-Control'] == 'no-store'


@pytest.mark.parametrize('status,continuation', [('pending', None), ('failed', None),
    ('expired', None), ('completed', 'pending'), ('completed', 'expired')])
def test_verifier_portrait_is_hidden_until_success_and_confirmation(monkeypatch, status, continuation):
    _, payload = portrait_result()
    payload.update(status=status, continuation_status=continuation)
    monkeypatch.setattr(test_app.requests, 'get', lambda *args, **kwargs:
                        SimpleNamespace(status_code=200, json=lambda: payload))
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    with client.session_transaction() as browser:
        browser['presentation_access'] = ['portrait-session']
    response = client.get('/portraits/portrait-session')
    assert response.status_code == 200
    assert response.get_json() == {'portraits': []}


@pytest.mark.parametrize('status', [403, 404, 502])
def test_verifier_portrait_preserves_hub_error(monkeypatch, status):
    monkeypatch.setattr(test_app.requests, 'get', lambda *args, **kwargs:
                        SimpleNamespace(status_code=status, json=lambda: {'error': 'unavailable'}))
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    with client.session_transaction() as browser:
        browser['presentation_access'] = ['portrait-session']
    response = client.get('/portraits/portrait-session')
    assert response.status_code == status
    assert response.headers['Cache-Control'] == 'no-store'
    assert 'portraits' not in response.get_json()


def test_verifier_portrait_does_not_fetch_remote_picture(monkeypatch):
    calls = []
    def get(url, **kwargs):
        calls.append(url)
        return SimpleNamespace(status_code=200, json=lambda: {'status': 'completed',
            'credentials': {'pid': [{'claims': {'picture': 'https://other.example/portrait.svg'}}]}})
    monkeypatch.setattr(test_app.requests, 'get', get)
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    with client.session_transaction() as browser:
        browser['presentation_access'] = ['portrait-session']
    assert client.get('/portraits/portrait-session').get_json() == {'portraits': []}
    assert calls == ['http://hub.example/api/v1/presentations/portrait-session']


def test_verifier_confirmation_displays_portrait_and_preserves_api_json(monkeypatch):
    raw, payload = portrait_result('JPEG2000')
    monkeypatch.setattr(test_app.requests, 'post', lambda *args, **kwargs:
                        SimpleNamespace(status_code=200, json=lambda: payload))
    client = test_app.create_verifier_app(TEST_SETTINGS).test_client()
    with client.session_transaction() as browser:
        browser['presentation_returns'] = {'test-return': 'portrait-session'}
    response = client.get('/callback/test-return?response_code=test-only')
    assert response.status_code == 200
    assert 'data:image/png;base64,' in response.text
    assert 'Format: JPEG2000' in response.text
    assert '40 × 60 pixels' in response.text
    assert f'Original image size: {len(raw)} bytes' in response.text
    assert 'Browser preview converted to PNG.' in response.text
    assert response.headers['Cache-Control'] == 'no-store'
