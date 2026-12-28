import json
import re
from html import unescape
from pathlib import Path
from types import SimpleNamespace

import pytest

import test_issuer_app as test_app
from sandbox_common import (
    SandboxSettings,
    fetch_public_json,
    is_smartphone_request,
    load_sandbox_api_keys,
)

TEST_SETTINGS = SandboxSettings(
    target="local",
    hub_api_base_url="http://hub.example",
    api_key="hub_live_TEST_ONLY",
    secrets_path=Path("sandbox-secrets.json"),
)


def test_duplicate_issuer_slug_gets_a_distinct_credential_selection_id():
    scenarios = test_app._validated_issuers(
        (
            {
                "name": "PID SD-JWT",
                "slug": "shared-issuer",
                "credential_configuration_id": "pid_sd_jwt",
                "claims": {"family_name": "Doe"},
            },
            {
                "name": "PID mdoc",
                "slug": "shared-issuer",
                "credential_configuration_id": "pid_mdoc",
                "claims": {"family_name": "Doe"},
            },
        )
    )

    assert [scenario["selection_id"] for scenario in scenarios] == [
        "shared-issuer",
        "shared-issuer:pid_mdoc",
    ]
    assert {scenario["slug"] for scenario in scenarios} == {"shared-issuer"}


def test_multi_credential_scenario_is_validated_and_deep_copied():
    por_claims = {"resident_address": "Athens"}
    pid_claims = {"family_name": "Doe"}
    scenarios = test_app._validated_issuers(
        (
            {
                "name": "PoR and PID",
                "slug": "shared-issuer",
                "credentials": [
                    {
                        "credential_configuration_id": "por_sd_jwt",
                        "claims": por_claims,
                    },
                    {
                        "credential_configuration_id": "pid_sd_jwt",
                        "claims": pid_claims,
                    },
                ],
            },
        )
    )

    por_claims["resident_address"] = "Changed"
    pid_claims["family_name"] = "Changed"

    assert scenarios[0]["credentials"] == [
        {
            "credential_configuration_id": "por_sd_jwt",
            "claims": {"resident_address": "Athens"},
        },
        {
            "credential_configuration_id": "pid_sd_jwt",
            "claims": {"family_name": "Doe"},
        },
    ]


def test_pre_authorized_scenario_accepts_duplicate_configuration_ids():
    scenarios = test_app._validated_issuers(
        (
            {
                "name": "Duplicate PID",
                "slug": "shared-issuer",
                "credentials": [
                    {
                        "credential_configuration_id": "pid_sd_jwt",
                        "claims": {"family_name": "Doe"},
                    },
                    {
                        "credential_configuration_id": "pid_sd_jwt",
                        "claims": {"family_name": "Martin"},
                    },
                ],
            },
        )
    )

    assert [
        credential["credential_configuration_id"]
        for credential in scenarios[0]["credentials"]
    ] == ["pid_sd_jwt", "pid_sd_jwt"]


def test_authorization_code_scenario_rejects_duplicate_configuration_ids():
    with pytest.raises(RuntimeError, match="configured more than once"):
        test_app._validated_issuers(
            (
                {
                    "name": "Duplicate PID",
                    "slug": "shared-issuer",
                    "grant_type": "authorization_code",
                    "authorization": {"mode": "test_consent"},
                    "credentials": [
                        {
                            "credential_configuration_id": "pid_sd_jwt",
                            "claims": {"family_name": "Doe"},
                        },
                        {
                            "credential_configuration_id": "pid_sd_jwt",
                            "claims": {"family_name": "Doe"},
                        },
                    ],
                },
            )
        )


def test_api_keys_are_loaded_from_sandbox_secrets(tmp_path):
    secrets_path = tmp_path / "sandbox-secrets.json"
    secrets_path.write_text(
        json.dumps(
            {
                "api_keys": {
                    "local": "hub_live_LOCAL_TEST_ONLY",
                    "aws": "hub_live_AWS_TEST_ONLY",
                }
            }
        ),
        encoding="utf-8",
    )
    assert load_sandbox_api_keys(secrets_path) == {
        "local": "hub_live_LOCAL_TEST_ONLY",
        "aws": "hub_live_AWS_TEST_ONLY",
    }


def test_public_protocol_fetch_falls_back_to_configured_hub_origin(monkeypatch):
    calls = []

    def fake_get(url, **kwargs):
        calls.append((url, kwargs))
        if url.startswith("http://192.168.0.20:5000"):
            raise test_app.requests.ConnectionError("No route to host")
        return SimpleNamespace(
            status_code=200,
            json=lambda: {"credential_issuer": "http://192.168.0.20:5000/issuer/test"},
        )

    monkeypatch.setattr(test_app.requests, "get", fake_get)

    document = fetch_public_json(
        TEST_SETTINGS,
        "http://192.168.0.20:5000/issuer/test/credential-offer/offer-test",
    )

    assert document["credential_issuer"].endswith("/issuer/test")
    assert [call[0] for call in calls] == [
        "http://192.168.0.20:5000/issuer/test/credential-offer/offer-test",
        "http://hub.example/issuer/test/credential-offer/offer-test",
    ]
    assert all("X-API-Key" not in call[1]["headers"] for call in calls)


def test_test_client_starts_with_issuer_menu(monkeypatch):
    def unavailable_metadata(*args, **kwargs):
        raise test_app.requests.ConnectionError("Hub unavailable")

    monkeypatch.setattr(test_app, "fetch_public_json", unavailable_metadata)
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()

    response = client.get("/")

    assert response.status_code == 200
    assert b"Select an Issuer" in response.data
    assert b"core-por-issuer" in response.data
    assert b"core-pid-issuer" in response.data
    assert b"proof_of_residence_sd_jwt" in response.data
    assert b"Description: pre authorized code" in response.data
    assert b"Generate QR Code" in response.data
    assert b"resident_address" not in response.data
    page = response.get_data(as_text=True)
    for panel in re.findall(
        r'<section class="profile-panel".*?</section>', page, flags=re.DOTALL
    ):
        numbers = re.findall(r'data-test-number="(\d+)"', panel)
        if 'data-profile="eudi_wallet"' in panel:
            assert numbers == ["1", "3", "4", "5", "6", "7"]
        elif 'data-profile="diip_v5"' in panel:
            assert numbers == ["3"]  # Preserve the two historical hidden route numbers.
        else:
            assert numbers == [str(number) for number in range(1, len(numbers) + 1)]


def test_issuer_health_reports_all_multi_scenario_configuration_ids():
    response = test_app.create_issuer_app(TEST_SETTINGS).test_client().get("/health")

    assert response.status_code == 200
    scenario = next(
        issuer
        for issuer in response.get_json()["issuers"]
        if issuer["name"] == next(
            entry["name"] for entry in test_app.ISSUERS
            if entry["selection_id"] == "core-por-issuer:por-pid"
        )
    )
    assert scenario["credential_configuration_ids"] == [
        "proof_of_residence_sd_jwt_v2",
        "eu.europa.ec.eudi.pid_jwt_vc",
    ]


def test_issuer_menu_groups_scenarios_into_four_visible_profile_tabs(monkeypatch):
    monkeypatch.setattr(test_app, "fetch_public_json", lambda *args, **kwargs: {})
    issuers = tuple(
        {
            "name": f"{label} PID SD-JWT",
            "profile": profile,
            "slug": slug,
            "credential_configuration_id": f"{profile}-pid",
            "claims": {"family_name": "Doe"},
        }
        for profile, label, slug in (
            ("core", "CORE", "core-issuer"),
            ("haip", "HAIP", "haip-issuer"),
            ("eudi_wallet", "EUDI", "eudi-issuer"),
            ("diip_v5", "DIIP", "diip-issuer"),
        )
    )
    client = test_app.create_issuer_app(
        TEST_SETTINGS,
        issuers=issuers,
    ).test_client()

    response = client.get("/")
    page = response.get_data(as_text=True)

    assert page.count('<button class="profile-tab') == 4
    assert page.count('role="tabpanel"') == 4
    assert 'id="issuer-tab-core"' in page
    assert 'id="issuer-panel-core"' in page
    assert 'id="issuer-panel-haip" role="tabpanel"' in page
    core_column = page.index('data-profile="core"')
    haip_column = page.index('data-profile="haip"')
    eudi_column = page.index('data-profile="eudi_wallet"')
    assert 'data-profile="diip_v5"' in page
    assert core_column < page.index("core-issuer") < haip_column
    assert haip_column < page.index("haip-issuer") < eudi_column
    assert eudi_column < page.index("eudi-issuer")
    assert "diip-issuer" in page
    assert re.findall(r'data-test-number="(\d+)"', page) == ["1", "1", "1", "1"]


def test_issuer_menu_uses_localized_credential_background_image(monkeypatch):
    calls = []

    def fake_fetch(settings, url, **kwargs):
        calls.append((url, kwargs))
        return {
            "credential_configurations_supported": {
                "pid": {
                    "credential_metadata": {
                        "display": [
                            {
                                "name": "Personal ID",
                                "locale": "en-US",
                                "background_color": "#123456",
                                "text_color": "#FFFFFF",
                            },
                            {
                                "name": "Identit\u00e9 personnelle",
                                "description": "Document d'identité numérique",
                                "locale": "fr-FR",
                                "background_image": {
                                    "uri": "https://issuer.example/pid-background.png"
                                },
                                "logo": {
                                    "uri": "https://issuer.example/pid-logo.svg",
                                    "alt_text": "Logo identité",
                                },
                            },
                        ]
                    }
                }
            }
        }

    monkeypatch.setattr(test_app, "fetch_public_json", fake_fetch)
    issuers = (
        {
            "name": "PID pre-authorized",
            "slug": "shared-pid",
            "credential_configuration_id": "pid",
            "claims": {"family_name": "Doe"},
        },
        {
            "name": "PID authorization code",
            "selection_id": "shared-pid:authorization-code",
            "slug": "shared-pid",
            "credential_configuration_id": "pid",
            "grant_type": "authorization_code",
            "authorization": {"mode": "test_consent"},
            "claims": {"family_name": "Doe"},
        },
    )
    client = test_app.create_issuer_app(TEST_SETTINGS, issuers).test_client()

    response = client.get("/", headers={"Accept-Language": "fr-FR,fr;q=0.9"})

    assert response.status_code == 200
    assert response.data.count(b'src="https://issuer.example/pid-background.png"') == 2
    assert response.data.count(b'class="credential-preview image"') == 2
    assert response.data.count(
        '<span class="credential-name">Identité personnelle</span>'.encode()
    ) == 2
    assert response.data.count(
        '<span class="credential-description">Document d&#39;identité numérique</span>'.encode()
    ) == 2
    assert response.data.count(b'class="credential-logo"') == 2
    assert response.data.count(b'src="https://issuer.example/pid-logo.svg"') == 2
    assert response.data.count('alt="Logo identité"'.encode()) == 2
    assert len(calls) == 1
    assert calls[0][0] == (
        "http://hub.example/.well-known/openid-credential-issuer/issuer/shared-pid"
    )
    assert calls[0][1] == {}


def test_issuer_menu_falls_back_to_credential_display_colors(monkeypatch):
    monkeypatch.setattr(
        test_app,
        "fetch_public_json",
        lambda *args, **kwargs: {
            "credential_configurations_supported": {
                "pid": {
                    "credential_metadata": {
                        "display": [
                            {
                                "name": "Personal ID",
                                "background_color": "#123456",
                                "text_color": "#FEDCBA",
                                "logo": {
                                    "uri": "data:image/png;base64,TEST",
                                },
                            }
                        ]
                    }
                }
            }
        },
    )
    issuer = {
        "name": "PID",
        "slug": "pid",
        "credential_configuration_id": "pid",
        "claims": {"family_name": "Doe"},
    }
    client = test_app.create_issuer_app(TEST_SETTINGS, (issuer,)).test_client()

    response = client.get("/")

    assert response.status_code == 200
    assert b'class="credential-preview colors"' in response.data
    assert (
        b'style="--credential-background: #123456; '
        b'--credential-text: #FEDCBA;"' in response.data
    )
    assert b"Personal ID" in response.data
    assert b'class="credential-name">Personal ID</span>' in response.data
    assert b'class="credential-logo"' in response.data
    assert b'src="data:image/png;base64,TEST"' in response.data
    assert b'alt="Personal ID logo"' in response.data


def test_issuer_menu_ignores_unsafe_display_metadata(monkeypatch):
    monkeypatch.setattr(
        test_app,
        "fetch_public_json",
        lambda *args, **kwargs: {
            "credential_configurations_supported": {
                "pid": {
                    "credential_metadata": {
                        "display": [
                            {
                                "name": "Personal ID",
                                "background_image": {"uri": "javascript:alert(1)"},
                                "background_color": "url(evil)",
                                "text_color": "#fff",
                            }
                        ]
                    }
                }
            }
        },
    )
    issuer = {
        "name": "PID",
        "slug": "pid",
        "credential_configuration_id": "pid",
        "claims": {"family_name": "Doe"},
    }
    client = test_app.create_issuer_app(TEST_SETTINGS, (issuer,)).test_client()

    response = client.get("/")

    assert response.status_code == 200
    assert b"javascript:alert" not in response.data
    assert b"url(evil)" not in response.data
    assert b"--credential-background: #F3F4F6" in response.data
    assert b"--credential-text: #fff" in response.data


def test_issuer_profile_defaults_to_core_and_rejects_unknown_values():
    base_issuer = {
        "name": "Issuer",
        "slug": "issuer",
        "credential_configuration_id": "configuration",
        "claims": {"claim": "value"},
    }

    normalized = test_app._validated_issuers((base_issuer,))[0]
    assert normalized["profile"] == "core"
    assert normalized["grant_type"] == test_app.PRE_AUTHORIZED_CODE_GRANT
    assert normalized["authorization"] is None

    try:
        test_app._validated_issuers((base_issuer | {"profile": "unknown"},))
    except RuntimeError as exc:
        assert "unsupported profile 'unknown'" in str(exc)
    else:
        raise AssertionError("An unsupported Issuer profile must be rejected")


def test_proof_of_residence_test_client_sends_expected_payload(monkeypatch):
    captured = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "issuance_id": "issuance-test-id",
                "qr_code_content": "openid-credential-offer://test",
            },
        )

    monkeypatch.setattr(test_app.requests, "post", fake_post)
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()

    response = client.post(
        "/start",
        data={"issuer": "core-por-issuer"},
    )

    assert response.status_code == 200
    assert captured["url"].endswith("/api/v1/issuances")
    assert captured["headers"]["X-API-Key"] == "hub_live_TEST_ONLY"
    assert captured["json"] == {
        "issuer": "core-por-issuer",
        "grant_type": test_app.PRE_AUTHORIZED_CODE_GRANT,
        "initiation_mode": "issuer_initiated",
        "credentials": [
            {
                "credential_configuration_id": "proof_of_residence_sd_jwt_v2",
                "claims": {
                    "resident_address": (
                        "100 Kifisias Avenue, Marousi 151 24, Athens, Greece"
                    ),
                    "street_name": "Kifisias Avenue",
                    "building_number": "100",
                    "postal_code": "151 24",
                    "locality": "Marousi",
                    "region": "Athens",
                    "country": "GR",
                },
            },
            {
                "credential_configuration_id": "proof_of_residence_sd_jwt_v2",
                "claims": {
                    "resident_address": "10 rue de la Paix, 75002 Paris, France",
                    "street_name": "rue de la Paix",
                    "building_number": "10",
                    "postal_code": "75002",
                    "locality": "Paris",
                    "region": "Ile-de-France",
                    "country": "FR",
                },
            },
        ],
        "tx_code": {
            "value": "123456",
            "input_mode": "numeric",
            "description": ("Enter the code displayed by the issuer test application"),
        },
        "expires_in": 300,
    }
    assert b'alt="Credential issuance QR code"' in response.data
    assert b'id="wallet-deep-link"' not in response.data


@pytest.mark.parametrize(
    ("selection_id", "grant_type", "authorization", "expects_tx_code"),
    [
        (
            "core-por-issuer:por-pid",
            test_app.PRE_AUTHORIZED_CODE_GRANT,
            None,
            True,
        ),
        (
            "core-por-issuer:por-pid-auth-code",
            "authorization_code",
            {"mode": "test_consent"},
            False,
        ),
    ],
)
def test_core_por_pid_scenarios_send_two_credentials(
    monkeypatch, selection_id, grant_type, authorization, expects_tx_code
):
    captured = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "issuance_id": "issuance-test-id",
                "qr_code_content": "openid-credential-offer://test",
            },
        )

    monkeypatch.setattr(test_app.requests, "post", fake_post)
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()

    response = client.post("/start", data={"issuer": selection_id})

    assert response.status_code == 200
    assert captured["url"].endswith("/api/v1/issuances")
    assert captured["json"]["issuer"] == "core-por-issuer"
    assert captured["json"]["grant_type"] == grant_type
    assert captured["json"]["credentials"] == [
        {
            "credential_configuration_id": "proof_of_residence_sd_jwt_v2",
            "claims": test_app.PROOF_OF_RESIDENCE_CLAIMS,
        },
        {
            "credential_configuration_id": "eu.europa.ec.eudi.pid_jwt_vc",
            "claims": test_app.PID_CLAIMS,
        },
    ]
    if authorization is None:
        assert captured["json"]["tx_code"]["value"] == test_app.TRANSACTION_CODE
        assert "authorization" not in captured["json"]
    else:
        assert captured["json"]["authorization"] == authorization
        assert "tx_code" not in captured["json"]
    assert (b"Transaction code" in response.data) is expects_tx_code
    assert b"proof_of_residence_sd_jwt" in response.data
    assert b"eu.europa.ec.eudi.pid_jwt_vc" in response.data
    assert b"const credentialCount = 2;" in response.data


@pytest.mark.parametrize(
    ("selection_id", "credential_configuration_id"),
    [
        ("core-pid-issuer:pid-auth-code", "eu.europa.ec.eudi.pid_jwt_vc"),
        ("core-pid-issuer:mdoc-auth-code", "eu.europa.ec.eudi.pid_mdoc"),
        ("greek-pid:pid-auth-code", "eu.europa.ec.eudi.pid_jwt_vc"),
        ("ques-attestation:qes-auth-code", "qtsp_service_user_sd_jwt"),
    ],
)
def test_core_authorization_code_scenarios_send_test_consent_without_tx_code(
    monkeypatch, selection_id, credential_configuration_id
):
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "issuance_id": "issuance-test-id",
                "qr_code_content": "openid-credential-offer://test",
            },
        )

    monkeypatch.setattr(test_app.requests, "post", fake_post)
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()

    response = client.post("/start", data={"issuer": selection_id})

    assert response.status_code == 200
    assert captured["json"]["grant_type"] == "authorization_code"
    assert captured["json"]["authorization"] == {"mode": "test_consent"}
    assert captured["json"]["credentials"][0][
        "credential_configuration_id"
    ] == credential_configuration_id
    assert "tx_code" not in captured["json"]
    if selection_id == "greek-pid:pid-auth-code":
        assert captured["json"]["issuer"] == "greek-pid"
        assert captured["json"]["credentials"][0]["claims"] == test_app.GR_PID
        assert captured["json"]["credentials"][0]["claims"]["portrait"].startswith("data:image/jpeg;base64,")
    assert b"Transaction code" not in response.data


def test_authorization_code_scenario_requires_an_interaction_configuration():
    issuer = {
        "name": "Authorization Code Issuer",
        "slug": "authorization-code-issuer",
        "credential_configuration_id": "pid",
        "grant_type": "authorization_code",
        "claims": {"family_name": "Doe"},
    }

    try:
        test_app._validated_issuers((issuer,))
    except RuntimeError as exc:
        assert "requires an authorization object" in str(exc)
    else:
        raise AssertionError("Authorization Code must configure an interaction")


def test_historical_por_after_pid_is_available_as_haip_16(monkeypatch):
    def unavailable(*args, **kwargs):
        raise test_app.requests.ConnectionError("Hub unavailable")

    monkeypatch.setattr(test_app.requests, "get", unavailable)
    haip = [scenario for scenario in test_app.ISSUERS if scenario["profile"] == "haip"]
    assert haip[14]["selection_id"] == "haip-employee-issuer:employee-after-pid"
    assert haip[15]["selection_id"] == "haip-por-issuer:por-after-pid"
    assert not any(s["selection_id"] == "core-por-issuer:por-after-pid" for s in test_app.ISSUERS)
    browser = test_app.create_issuer_app(TEST_SETTINGS).test_client()
    menu = browser.get("/")
    assert b"haip-por-issuer:por-after-pid" in menu.data
    page = browser.get("/haip/16")
    assert page.status_code == 200
    assert b"PoR after PID verification" in page.data
    assert b"fictitious" in page.data


def test_por_after_pid_scenario_sends_no_initial_claims(monkeypatch):
    captured = {}

    def fake_post(url, **kwargs):
        captured["url"] = url
        captured.update(kwargs)
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "issuance_id": "issuance-test-id",
                "qr_code_content": "openid-credential-offer://test",
            },
        )

    monkeypatch.setattr(test_app.requests, "post", fake_post)
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()

    response = client.post(
        "/start", data={"issuer": "haip-por-issuer:por-after-pid"}
    )

    assert response.status_code == 200
    assert captured["json"]["authorization"] == {
        "mode": "openid4vp",
        "verifier": "haip-verifier-2",
        "presentation_configuration_id": "pid-sd-jwt",
    }
    assert captured["json"]["credentials"] == [
        {"credential_configuration_id": "proof_of_residence_sd_jwt_v2"}
    ]
    assert "tx_code" not in captured["json"]


def test_por_after_pid_polling_finalizes_application_claims(monkeypatch):
    issuance = {
        "issuance_id": "issuance-test-id",
        "status": "pending",
        "expires_at": "2030-01-01T00:00:00+00:00",
        "credentials": [
            {
                "item_id": 42,
                "credential_configuration_id": "proof_of_residence_sd_jwt_v2",
                "status": "pending",
            }
        ],
        "authorization": {
            "mode": "openid4vp",
            "status": "awaiting_application",
            "presentation": {
                "status": "completed",
                "credentials": {
                    "pid": [
                        {
                            "format": "dc+sd-jwt",
                            "claims": {
                                "family_name": "Doe",
                                "given_name": "Jane",
                                "birthdate": "1990-01-01",
                            },
                        }
                    ]
                },
            },
        },
    }
    captured = {}

    def fake_get(url, **kwargs):
        return SimpleNamespace(status_code=200, json=lambda: issuance)

    def fake_post(url, **kwargs):
        if url.endswith("/api/v1/issuances"):
            return SimpleNamespace(
                status_code=201,
                json=lambda: {
                    "issuance_id": "issuance-test-id",
                    "qr_code_content": "openid-credential-offer://test",
                },
            )
        captured["url"] = url
        captured.update(kwargs)
        return SimpleNamespace(
            status_code=200,
            json=lambda: issuance
            | {
                "authorization": issuance["authorization"]
                | {"status": "ready_for_authorization"}
            },
        )

    monkeypatch.setattr(test_app.requests, "get", fake_get)
    monkeypatch.setattr(test_app.requests, "post", fake_post)
    start_client = test_app.create_issuer_app(TEST_SETTINGS, issuers=test_app.SPECIAL_ISSUER_SCENARIOS).test_client()

    started = start_client.post(
        "/start", data={"issuer": "core-por-issuer:por-after-pid"}
    )
    assert started.status_code == 200
    status_match = re.search(
        r"const statusUrl = (\"[^\"]+\");",
        started.get_data(as_text=True),
    )
    assert status_match is not None
    status_url = json.loads(status_match.group(1))

    # A second Flask application simulates another AWS Gunicorn worker. The
    # signed status context must not depend on process-local memory.
    polling_client = test_app.create_issuer_app(TEST_SETTINGS, issuers=test_app.SPECIAL_ISSUER_SCENARIOS).test_client()
    tampered = polling_client.get(status_url + "x")
    assert tampered.status_code == 400
    assert tampered.get_json()["error"] == "invalid_sandbox_scenario"
    response = polling_client.get(status_url)

    assert response.status_code == 200
    assert captured["url"].endswith(
        "/api/v1/issuances/issuance-test-id/authorization/finalize"
    )
    assert captured["json"] == {
        "outcome": "ready",
        "credentials": [
            {
                "item_id": 42,
                "claims": test_app.SECOND_PROOF_OF_RESIDENCE_CLAIMS,
            }
        ],
    }


def test_issuance_page_displays_offer_and_metadata_json_without_api_key(
    monkeypatch,
):
    public_gets = []

    def fake_post(url, **kwargs):
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "issuance_id": "issuance-test-id",
                "credential_offer_uri": (
                    "https://issuer.example/issuer/core-por-issuer/"
                    "credential-offer/offer-test"
                ),
                "qr_code_content": "openid-credential-offer://test",
            },
        )

    documents = {
        "http://hub.example/issuer/core-por-issuer/credential-offer/offer-test": {
            "credential_issuer": "https://issuer.example/issuer/core-por-issuer",
            "credential_configuration_ids": ["proof_of_residence_sd_jwt"],
        },
        (
            "http://hub.example/.well-known/openid-credential-issuer/"
            "issuer/core-por-issuer"
        ): {
            "credential_issuer": "https://issuer.example/issuer/core-por-issuer",
            "authorization_servers": [
                "https://authorization.example/authorization-server/core-as"
            ],
        },
        (
            "https://authorization.example/.well-known/oauth-authorization-server/"
            "authorization-server/core-as"
        ): {
            "issuer": "https://authorization.example/authorization-server/core-as",
            "token_endpoint": (
                "https://authorization.example/authorization-server/core-as/token"
            ),
        },
    }

    def fake_get(url, **kwargs):
        public_gets.append((url, kwargs))
        return SimpleNamespace(status_code=200, json=lambda: documents[url])

    monkeypatch.setattr(test_app.requests, "post", fake_post)
    monkeypatch.setattr(test_app.requests, "get", fake_get)
    response = (
        test_app.create_issuer_app(TEST_SETTINGS)
        .test_client()
        .post("/start", data={"issuer": "core-por-issuer"})
    )

    page = unescape(response.get_data(as_text=True))
    assert response.status_code == 200
    assert "Credential Offer (JSON)" in page
    assert "Credential Issuer Metadata (JSON)" in page
    assert "Authorization Server Metadata (JSON)" in page
    assert '"credential_configuration_ids": [' in page
    assert '"token_endpoint":' in page
    assert len(public_gets) == 3
    assert public_gets[0][0].startswith("http://hub.example/issuer/")
    assert public_gets[1][0].startswith(
        "http://hub.example/.well-known/openid-credential-issuer/"
    )
    assert public_gets[2][0].startswith("https://authorization.example/")
    assert all("X-API-Key" not in call[1]["headers"] for call in public_gets)


def test_smartphone_receives_deep_link_button_instead_of_qr_code(monkeypatch):
    deep_link = (
        "openid-credential-offer://?credential_offer_uri="
        "https%3A%2F%2Fissuer.example%2Foffer%2F123"
    )

    def fake_post(url, **kwargs):
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "issuance_id": "issuance-test-id",
                "qr_code_content": deep_link,
            },
        )

    monkeypatch.setattr(test_app.requests, "post", fake_post)
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()

    response = client.post(
        "/start",
        data={"issuer": "core-por-issuer"},
        headers={
            "User-Agent": (
                "Mozilla/5.0 (iPhone; CPU iPhone OS 18_0 like Mac OS X) "
                "AppleWebKit/605.1.15 Mobile/15E148 Safari/604.1"
            )
        },
    )

    assert response.status_code == 200
    assert b'id="wallet-deep-link"' in response.data
    assert f'href="{deep_link}"'.encode() in response.data
    assert b"Open in your wallet" in response.data
    assert b'alt="Credential issuance QR code"' not in response.data


def test_credential_offer_is_removed_after_pre_authorized_code_is_consumed(
    monkeypatch,
):
    def fake_post(url, **kwargs):
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "issuance_id": "issuance-test-id",
                "qr_code_content": "openid-credential-offer://test",
            },
        )

    monkeypatch.setattr(test_app.requests, "post", fake_post)
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()

    response = client.post("/start", data={"issuer": "core-por-issuer"})

    assert response.status_code == 200
    assert b'id="credential-offer"' in response.data
    assert b'id="credential-offer-details"' in response.data
    assert (
        b'new Set(["in_progress", "partially_issued", "completed", '
        b'"failed", "expired"])' in response.data
    )
    assert b"credentialOffer.remove();" in response.data
    assert b"credentialOfferDetails.remove();" in response.data


def test_mobile_client_hint_takes_precedence_over_user_agent():
    assert (
        is_smartphone_request(
            {"Sec-CH-UA-Mobile": "?1", "User-Agent": "Desktop Browser"}
        )
        is True
    )
    assert (
        is_smartphone_request(
            {
                "Sec-CH-UA-Mobile": "?0",
                "User-Agent": "Mozilla/5.0 (Linux; Android 15; Mobile)",
            }
        )
        is False
    )


def test_browser_cannot_override_fixed_claims(monkeypatch):
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "issuance_id": "issuance-test-id",
                "qr_code_content": "openid-credential-offer://test",
            },
        )

    monkeypatch.setattr(test_app.requests, "post", fake_post)
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()

    response = client.post(
        "/start",
        data={
            "issuer": "core-por-issuer",
            "resident_address": "Browser supplied value",
            "country": "XX",
        },
    )

    assert response.status_code == 200
    assert captured["json"]["credentials"][0]["claims"] == (
        test_app.PROOF_OF_RESIDENCE_CLAIMS
    )


def test_pid_scenario_uses_its_fixed_configuration_and_claims(monkeypatch):
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "issuance_id": "issuance-test-id",
                "qr_code_content": "openid-credential-offer://test",
            },
        )

    monkeypatch.setattr(test_app.requests, "post", fake_post)
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()

    response = client.post("/start", data={"issuer": "core-pid-issuer"})

    assert response.status_code == 200
    credential = captured["json"]["credentials"][0]
    assert credential["credential_configuration_id"] == "eu.europa.ec.eudi.pid_jwt_vc"
    assert credential["claims"] == test_app.PID_CLAIMS


def test_pid_mdoc_scenario_uses_dedicated_issuer_slug(monkeypatch):
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "issuance_id": "issuance-test-id",
                "qr_code_content": "openid-credential-offer://test",
            },
        )

    monkeypatch.setattr(test_app.requests, "post", fake_post)
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()

    response = client.post(
        "/start",
        data={"issuer": "core-pid-issuer-mdoc"},
    )

    assert response.status_code == 200
    assert captured["json"]["issuer"] == "core-pid-issuer-mdoc"
    assert captured["json"]["credentials"][0][
        "credential_configuration_id"
    ] == "eu.europa.ec.eudi.pid_mdoc"
    assert captured["json"]["credentials"][0]["claims"] == test_app.PID_MDOC_CLAIMS


def test_selected_issuer_controls_api_payload(monkeypatch):
    captured = {}
    second_issuer = {
        "name": "Second Issuer",
        "slug": "second-issuer",
        "credential_configuration_id": "second-proof-of-residence",
        "claims": {"test_claim": "fixed value"},
    }

    def fake_post(url, **kwargs):
        captured.update(kwargs)
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "issuance_id": "issuance-test-id",
                "qr_code_content": "openid-credential-offer://test",
            },
        )

    monkeypatch.setattr(test_app.requests, "post", fake_post)
    client = test_app.create_issuer_app(
        TEST_SETTINGS,
        issuers=(test_app.ISSUERS[0], second_issuer),
    ).test_client()

    response = client.post(
        "/start",
        data={"issuer": "second-issuer"},
    )

    assert response.status_code == 200
    assert captured["json"]["issuer"] == "second-issuer"
    assert (
        captured["json"]["credentials"][0]["credential_configuration_id"]
        == "second-proof-of-residence"
    )
    assert captured["json"]["credentials"][0]["claims"] == {"test_claim": "fixed value"}


@pytest.mark.parametrize('profile,number,slug,grant', [
    ('core', 13, 'core-employee-issuer', 'pre-authorized'),
    ('core', 14, 'core-employee-issuer', 'auth-code'),
    ('haip', 11, 'haip-employee-issuer', 'pre-authorized'),
    ('haip', 12, 'haip-employee-issuer', 'auth-code'),
])
def test_employee_mdoc_scenarios(monkeypatch, profile, number, slug, grant):
    captured = {}
    def fake_post(url, **kwargs):
        captured.update(kwargs['json'])
        return SimpleNamespace(status_code=201, json=lambda: {
            'issuance_id': 'employee-test', 'qr_code_content': 'openid-credential-offer://test',
        })
    monkeypatch.setattr(test_app.requests, 'post', fake_post)
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()
    detail = client.get(f'/{profile}/{number}')
    assert detail.status_code == 200
    assert b'Employee mdoc' in detail.data
    response = client.post('/start', data={'issuer': f'{slug}:{grant}'})
    assert response.status_code == 200
    assert captured['issuer'] == slug
    assert captured['initiation_mode'] == 'issuer_initiated'
    assert captured['credentials'] == [{
        'credential_configuration_id': 'employee_mdoc',
        'claims': test_app.EMPLOYEE_MDOC_CLAIMS,
    }]
    if grant == 'auth-code':
        assert captured['grant_type'] == 'authorization_code'
        assert captured['authorization'] == {'mode': 'test_consent'}
        assert 'tx_code' not in captured
    else:
        assert captured['grant_type'] == test_app.PRE_AUTHORIZED_CODE_GRANT
        assert captured['tx_code']['value'] == test_app.TRANSACTION_CODE
        assert 'authorization' not in captured




def test_unknown_issuer_is_not_sent_to_hub(monkeypatch):
    def unexpected_post(*args, **kwargs):
        raise AssertionError("Hub API must not be called")

    monkeypatch.setattr(test_app.requests, "post", unexpected_post)
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()

    response = client.post("/start", data={"issuer": "unknown"})

    assert response.status_code == 302
    assert response.location.endswith("/?error=Select+one+of+the+configured+Issuers.")


def test_issuer_configuration_enforces_current_scenario_limit():
    issuers = tuple(
        {
            "name": f"Issuer {index}",
            "slug": f"issuer-{index}",
            "credential_configuration_id": "proof_of_residence_sd_jwt",
            "claims": {"index": index},
        }
        for index in range(test_app.MAX_ISSUER_SCENARIOS + 1)
    )

    assert len(test_app._validated_issuers(issuers[:-1])) == test_app.MAX_ISSUER_SCENARIOS
    try:
        test_app._validated_issuers(issuers)
    except RuntimeError as exc:
        assert str(exc) == (
            f"At most {test_app.MAX_ISSUER_SCENARIOS} Issuer scenarios can be configured per target"
        )
    else:
        raise AssertionError("A scenario beyond the configured limit must be rejected")


def test_issuer_configuration_requires_fixed_claims():
    try:
        test_app._validated_issuers(
            (
                {
                    "name": "Issuer",
                    "slug": "issuer",
                    "credential_configuration_id": "configuration",
                },
            )
        )
    except RuntimeError as exc:
        assert str(exc) == "Issuer 'issuer' must define non-empty fixed claims"
    else:
        raise AssertionError("An Issuer without fixed claims must be rejected")


@pytest.mark.parametrize("profile", ["core", "haip", "eudi_wallet", "diip_v5"])
def test_verify_before_issue_sandbox_profiles(profile):
    scenario = next(
        issuer for issuer in test_app.SPECIAL_ISSUER_SCENARIOS
        if issuer["selection_id"] == "haip-por-issuer:por-after-pid"
    )
    scenario = scenario | {"profile": profile}
    if profile in {"core", "haip"}:
        normalized = test_app._validated_issuers((scenario,))[0]
        assert normalized["authorization"]["mode"] == "openid4vp"
        assert "claims" not in normalized["credentials"][0]
    else:
        with pytest.raises(RuntimeError, match="limited to profiles core and haip"):
            test_app._validated_issuers((scenario,))


@pytest.mark.parametrize('selection,start', [
    ('haip-pid-issuer-mdoc:offer', 'issuer_initiated'),
])
def test_mdoc_conformance_actions_explicitly_select_the_start(monkeypatch, selection, start):
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(kwargs['json'])
        document = ({'issuer_url': 'https://hub.example/issuer/haip-pid-issuer-mdoc',
                     'initiation_mode': 'wallet_initiated', 'status': 'configured'}
                    if start == 'wallet_initiated' else
                    {'issuance_id': 'offer-session', 'qr_code_content': 'openid-credential-offer://test'})
        return SimpleNamespace(status_code=201, json=lambda: document)

    monkeypatch.setattr(test_app.requests, 'post', fake_post)
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()
    response = client.post('/start', data={'issuer': selection})
    assert response.status_code == 200
    assert captured['issuer'] == 'haip-pid-issuer-mdoc'
    assert captured['initiation_mode'] == start
    assert captured['authorization'] == {'mode': 'test_consent'}
    credential = captured['credentials'][0]
    if start == 'wallet_initiated':
        assert 'claims' not in credential
    else:
        assert credential['claims']['address_street_address'] == '10 rue de la Paix'




def test_mobile_menu_and_numbered_test_offer_direct_wallet_opening(monkeypatch):
    monkeypatch.setattr(test_app, "fetch_public_json", lambda *args: {})
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()
    for path in ("/", "/core/1"):
        mobile = client.get(path, headers={"User-Agent": "iPhone"})
        assert mobile.status_code == 200
        assert b"Open in your wallet" in mobile.data
        assert b"Generate QR Code" not in mobile.data
        assert b'name="open_wallet" value="1"' in mobile.data
        desktop = client.get(path)
        assert b"Generate QR Code" in desktop.data
        assert b'name="open_wallet"' not in desktop.data


def test_mobile_menu_submission_opens_exact_generated_offer(monkeypatch):
    deep_link = "openid-credential-offer://?credential_offer_uri=https%3A%2F%2Fissuer.example%2Foffer%2F123"
    monkeypatch.setattr(
        test_app.requests,
        "post",
        lambda *args, **kwargs: SimpleNamespace(
            status_code=201,
            json=lambda: {"issuance_id": "mobile-test", "qr_code_content": deep_link},
        ),
    )
    monkeypatch.setattr(test_app, "_load_issuer_protocol_documents", lambda *args: {})
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()
    auto_open = b'window.location.href = document.getElementById("wallet-deep-link").href;'
    for headers, expected_auto_open in (({"User-Agent": "iPhone"}, True), ({}, False)):
        response = client.post(
            "/start", data={"issuer": "core-por-issuer", "open_wallet": "1"}, headers=headers
        )
        assert response.status_code == 200
        assert (auto_open in response.data) == expected_auto_open
        if expected_auto_open:
            assert f'href="{deep_link}"'.encode() in response.data
            assert b'alt="Credential issuance QR code"' not in response.data
        assert TEST_SETTINGS.api_key.encode() not in response.data


def test_age_issuance_uses_existing_issuer_and_minimal_dataset(monkeypatch):
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(kwargs['json'])
        return SimpleNamespace(status_code=201, json=lambda: {
            'issuance_id': 'age-test', 'qr_code_content': 'openid-credential-offer://test',
        })

    monkeypatch.setattr(test_app.requests, 'post', fake_post)
    response = test_app.create_issuer_app(TEST_SETTINGS).test_client().post(
        '/start', data={'issuer': 'age-verification-issuer:pre-authorized'},
    )
    assert response.status_code == 200
    assert captured['issuer'] == 'age-verification-issuer'
    assert captured['credentials'] == [{
        'credential_configuration_id': 'eu.europa.ec.av.1',
        'claims': {'age_over_18': True},
    }]
    assert captured['grant_type'] == test_app.PRE_AUTHORIZED_CODE_GRANT


def test_mdl_pre_authorized_sandbox_sends_portrait(monkeypatch):
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(kwargs['json'])
        return SimpleNamespace(status_code=201, json=lambda: {
            'issuance_id': 'mdl-test', 'qr_code_content': 'openid-credential-offer://test',
        })

    monkeypatch.setattr(test_app.requests, 'post', fake_post)
    response = test_app.create_issuer_app(TEST_SETTINGS).test_client().post(
        '/start', data={'issuer': 'core-mdl-issuer:pre-authorized'},
    )
    assert response.status_code == 200
    assert captured['issuer'] == 'core-mdl-issuer'
    assert captured['grant_type'] == test_app.PRE_AUTHORIZED_CODE_GRANT
    dataset = captured['credentials'][0]
    assert dataset['credential_configuration_id'] == 'mdl'
    assert dataset['claims']['portrait'].startswith('data:image/jpeg;base64,')
    assert dataset['claims']['driving_privileges'][0]['vehicle_category_code'] == 'B'


@pytest.mark.parametrize('selection_id,issuer_slug,configuration_id', [
    ('haip-mdl-issuer:pre-authorized', 'haip-mdl-issuer', 'mdl'),
    ('haip-age-verification-issuer:pre-authorized', 'haip-age-verification-issuer', 'eu.europa.ec.av.1'),
])
def test_haip_mdl_and_age_pre_authorized_scenarios(monkeypatch, selection_id, issuer_slug, configuration_id):
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(kwargs['json'])
        return SimpleNamespace(status_code=201, json=lambda: {
            'issuance_id': 'haip-test', 'qr_code_content': 'openid-credential-offer://test',
        })

    monkeypatch.setattr(test_app.requests, 'post', fake_post)
    response = test_app.create_issuer_app(TEST_SETTINGS).test_client().post(
        '/start', data={'issuer': selection_id},
    )
    assert response.status_code == 200
    assert captured['issuer'] == issuer_slug
    assert captured['grant_type'] == test_app.PRE_AUTHORIZED_CODE_GRANT
    assert 'authorization' not in captured
    assert captured['initiation_mode'] == 'issuer_initiated'
    assert captured['credentials'][0]['credential_configuration_id'] == configuration_id
    claims = captured['credentials'][0]['claims']
    if configuration_id == 'mdl':
        assert claims == test_app.DRIVING_LICENCE_CLAIMS
        assert claims['portrait'].startswith('data:image/jpeg;base64,')
    else:
        assert claims == {'age_over_18': True}


def test_single_haip_pid_mdoc_scenario_preserves_existing_numbers(monkeypatch):
    scenarios = [s for s in test_app.ISSUERS if s["profile"] == "haip"]
    assert scenarios[7]["selection_id"] == "haip-pid-issuer-mdoc:offer"
    assert scenarios[12]["selection_id"] == "haip-por-issuer:deferred"
    scenario = scenarios[13]
    assert scenario["slug"] == "haip-pid-issuer-mdoc-single"
    assert scenario["credentials"] == scenarios[7]["credentials"]
    captured = {}
    def post(url, **kwargs):
        captured.update(kwargs["json"])
        return SimpleNamespace(status_code=201, json=lambda: {
            "issuance_id": "single", "qr_code_content": "openid-credential-offer://test"})
    monkeypatch.setattr(test_app.requests, "post", post)
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()
    assert client.get("/haip/14").status_code == 200
    assert client.post("/start", data={"issuer": scenario["selection_id"]}).status_code == 200
    assert captured["issuer"] == scenario["slug"]
    assert "authorization" not in captured
    assert captured["grant_type"] == test_app.PRE_AUTHORIZED_CODE_GRANT
    assert len(captured["credentials"]) == 1
    assert captured["tx_code"]["value"] == "123456"
    assert captured["tx_code"]["input_mode"] == "numeric"


def test_every_pid_sd_jwt_sandbox_dataset_includes_the_demo_portrait():
    profiles = set()
    for case in test_app.ISSUERS:
        for credential in case.get("credentials", []):
            if credential["credential_configuration_id"] == "eu.europa.ec.eudi.pid_jwt_vc":
                profiles.add(case["profile"])
                assert credential["claims"]["portrait"] == test_app.GR_PID["portrait"]
    assert profiles == {"core", "haip", "diip_v5"}


def test_diip_employee_badge_tab_and_pre_authorized_http_payload(monkeypatch):
    captured = {}
    monkeypatch.setattr(test_app, 'fetch_public_json', lambda *a, **k: {})

    def post(url, **kwargs):
        captured.update(url=url, **kwargs)
        return SimpleNamespace(status_code=201, json=lambda: {
            'issuance_id': 'employee-test', 'qr_code_content': 'openid-credential-offer://test',
        })

    monkeypatch.setattr(test_app.requests, 'post', post)
    client = test_app.create_issuer_app(TEST_SETTINGS).test_client()
    page = client.get('/').get_data(as_text=True)
    panel = next(p for p in re.findall(r'<section class="profile-panel".*?</section>', page, re.S)
                 if 'data-profile="diip_v5"' in p)
    assert 'DIIP v5' in page
    assert 'diip-employee-issuer' in panel
    assert 'diip-pid-issuer' not in panel
    assert 'diip-qes-attestation' not in panel
    assert '/diip_v5/3' in panel
    assert b'Employee badge EAA' in client.get('/diip_v5/3').data
    response = client.post('/start', data={'issuer': 'diip-employee-issuer:pre-authorized'})
    assert response.status_code == 200
    assert captured['url'] == 'http://hub.example/api/v1/issuances'
    payload = captured['json']
    assert payload['issuer'] == 'diip-employee-issuer'
    assert payload['grant_type'] == test_app.PRE_AUTHORIZED_CODE_GRANT
    assert payload['tx_code']['value'] == test_app.TRANSACTION_CODE
    assert payload['credentials'] == [{
        'credential_configuration_id': 'employee_sd_jwt',
        'claims': test_app.EMPLOYEE_SD_JWT_CLAIMS,
    }]
    assert 'portrait' not in payload['credentials'][0]['claims']
    assert TEST_SETTINGS.api_key.encode() not in response.data


def test_all_core_haip_pid_datasets_supply_portrait():
    for scenario in test_app.ISSUERS:
        if scenario['profile'] not in {'core', 'haip'}:
            continue
        for credential in scenario['credentials']:
            if 'pid' in credential['credential_configuration_id']:
                if scenario['selection_id'] == 'haip-pid-issuer-mdoc-single:eileen-collins-jp2':
                    import base64
                    image = base64.b64decode(credential['claims']['portrait'], validate=True)
                    assert image.startswith(b'\x00\x00\x00\x0cjP  \r\n\x87\n')
                else:
                    assert credential['claims']['portrait'] == test_app.GR_PID['portrait'], scenario['selection_id']
