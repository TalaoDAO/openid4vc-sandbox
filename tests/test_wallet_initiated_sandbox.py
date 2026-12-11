import copy
import re
from types import SimpleNamespace
from urllib.parse import parse_qs, urlparse

import pytest

import test_issuer_app as issuer_app
from tests.test_issuer_test_app import TEST_SETTINGS


@pytest.mark.parametrize("slug,configuration_id", [
    ("haip-wallet-pid", "eu.europa.ec.eudi.pid_jwt_vc"),
    ("haip-wallet-pid-mdoc", "eu.europa.ec.eudi.pid_mdoc"),
])
def test_wallet_sandbox_prepares_via_existing_api_and_displays_issuer_url(monkeypatch, slug, configuration_id):
    captured = {}

    def fake_post(url, **kwargs):
        captured.update(kwargs)
        captured["url"] = url
        return SimpleNamespace(
            status_code=201,
            json=lambda: {
                "issuer": slug, "status": "configured",
                "initiation_mode": "wallet_initiated",
                "issuer_url": f"https://hub.example/issuer/{slug}",
                "expires_at": "2026-10-10T18:00:00Z",
            },
        )

    monkeypatch.setattr(issuer_app.requests, "post", fake_post)
    application = issuer_app.create_issuer_app(TEST_SETTINGS)
    client = application.test_client()
    response = client.post("/start", data={"issuer": slug})
    assert response.status_code == 200
    assert captured["url"].endswith("/api/v1/issuances")
    payload = captured["json"]
    assert payload["authorization"] == {"mode": "test_consent"}
    assert payload["credentials"][0]["credential_configuration_id"] == configuration_id
    assert "claims" not in payload["credentials"][0]
    assert payload["initiation_mode"] == "wallet_initiated"
    assert "tx_code" not in payload
    assert f"https://hub.example/issuer/{slug}".encode() in response.data
    assert b"qr-code" not in response.data
    assert TEST_SETTINGS.api_key.encode() not in response.data
    assert b"worker is needed" in response.data
    import re

    status_url = (
        re.search(rb'const statusUrl = "([^"]+)"', response.data).group(1).decode()
    )
    token = parse_qs(urlparse(status_url).query)["status_token"][0]
    assert token
    monkeypatch.setattr(
        issuer_app.requests,
        "get",
        lambda *args, **kwargs: SimpleNamespace(
            status_code=200,
            json=lambda: {"issuances": [{"issuance_id": "wallet-session", "status": "completed"}], "next_cursor": None},
        ),
    )
    assert client.get(status_url).get_json()["wallet_sessions"][0]["status"] == "completed"


def test_wallet_por_sandbox_finalizes_each_verified_pid_session(monkeypatch):
    import re
    posted = []
    window = {
        "issuer": "haip-wallet-por", "initiation_mode": "wallet_initiated",
        "issuer_url": "https://hub.example/issuer/haip-wallet-por",
        "status": "pending", "authorization": {"mode": "openid4vp"},
    }
    def fake_post(url, **kwargs):
        posted.append((url, kwargs["json"]))
        if url.endswith("/api/v1/issuances"):
            return SimpleNamespace(status_code=201, json=lambda: window)
        assert url.endswith("/verified/authorization/finalize")
        return SimpleNamespace(status_code=200, json=lambda: {
            "issuance_id": "verified", "status": "pending",
            "authorization": {"status": "ready_for_authorization"},
        })
    def fake_get(url, **kwargs):
        if url.endswith("wallet-sessions"):
            return SimpleNamespace(status_code=200, json=lambda: {
                "issuances": [{
                    "issuance_id": "verified", "status": "pending",
                    "authorization": {"status": "awaiting_application",
                        "presentation": {"status": "completed", "credentials": {
                            "pid": [{"claims": {"given_name": "Alice"}}]}}},
                    "credentials": [{"item_id": 42,
                        "credential_configuration_id": "proof_of_residence_sd_jwt_v2"}],
                }, {
                    "issuance_id": "waiting", "status": "pending",
                    "authorization": {"status": "presentation_pending"},
                }], "next_cursor": None,
            })
        return SimpleNamespace(status_code=200, json=lambda: window)
    monkeypatch.setattr(issuer_app.requests, "post", fake_post)
    monkeypatch.setattr(issuer_app.requests, "get", fake_get)
    import copy
    scenario = copy.deepcopy(next(s for s in issuer_app.ISSUERS if s["selection_id"] == "haip-por-issuer:por-after-pid"))
    scenario.update(slug="haip-wallet-por", selection_id="haip-wallet-por:por-after-pid", initiation_mode="wallet_initiated")
    client = issuer_app.create_issuer_app(TEST_SETTINGS, issuers=(scenario,)).test_client()
    response = client.post("/start", data={"issuer": "haip-wallet-por:por-after-pid"})
    assert response.status_code == 200
    assert b"Present an existing PID" in response.data
    assert b"permanent direct-start configuration" in response.data
    assert b"until expiry" not in response.data
    assert b"qr-code" not in response.data
    assert "claims" not in posted[0][1]["credentials"][0]
    assert posted[0][1]["authorization"]["mode"] == "openid4vp"
    status_url = re.search(rb'const statusUrl = "([^"]+)"', response.data).group(1).decode()
    poll = client.get(status_url)
    assert poll.status_code == 200, poll.get_json()
    assert len(posted) == 2
    assert posted[1][1] == {"outcome": "ready", "credentials": [{
        "item_id": 42, "claims": issuer_app.SECOND_PROOF_OF_RESIDENCE_CLAIMS,
    }]}
    assert poll.get_json()["wallet_sessions"][1]["authorization"]["status"] == "presentation_pending"


def test_sandbox_has_sd_jwt_and_mdoc_wallet_initiated_scenarios():
    scenarios = [s for s in issuer_app.ISSUERS if s["initiation_mode"] == "wallet_initiated"]
    assert {s["slug"] for s in scenarios} == {
        "haip-wallet-pid", "haip-wallet-pid-mdoc"
    }
    for scenario in scenarios:
        assert scenario["profile"] == "haip"
        assert scenario["authorization"] == {"mode": "test_consent"}
        assert scenario["grant_type"] == "authorization_code"


@pytest.mark.parametrize("slug,dataset", [
    ("haip-wallet-pid", issuer_app.PID_CLAIMS),
    ("haip-wallet-pid-mdoc", {k: v for k, v in issuer_app.PID_MDOC_CLAIMS.items() if k != "address"}),
])
@pytest.mark.parametrize("mode", ["test_direct", "test_consent"])
def test_sandbox_supplies_fixed_dataset_for_each_wallet_session(slug, dataset, mode):
    scenario = next(s for s in issuer_app.ISSUERS if s["slug"] == slug)
    for item_id in (41, 42):
        payload = issuer_app._application_finalization_payload(scenario, {
            "authorization": {"mode": mode, "status": "awaiting_application"},
            "credentials": [{"item_id": item_id, "credential_configuration_id": scenario["credentials"][0]["credential_configuration_id"]}],
        })
        assert payload == {"outcome": "ready", "credentials": [{"item_id": item_id, "claims": dataset}]}


def test_expired_and_terminal_sessions_do_not_block_new_wallet(monkeypatch):
    scenario = next(s for s in issuer_app.ISSUERS if s["slug"] == "haip-wallet-pid")
    def session(identifier, **overrides):
        return {
            "issuance_id": identifier, "status": "pending",
            "authorization": {"mode": "test_direct", "status": "awaiting_application"},
            "credentials": [{"item_id": 42, "credential_configuration_id": "eu.europa.ec.eudi.pid_jwt_vc"}],
            **overrides,
        }
    sessions = [
        session("expired", expires_at="2000-01-01T00:00:00Z"),
        session("finished", status="completed"),
        session("expired-during-finalize"),
        session("new-wallet"),
    ]
    finalized_ids = []
    def fake_post(url, **kwargs):
        if url.endswith("/api/v1/issuances"):
            return SimpleNamespace(status_code=201, json=lambda: {
                "issuer": scenario["slug"], "initiation_mode": "wallet_initiated",
                "issuer_url": "https://hub.example/issuer/haip-wallet-pid", "status": "configured",
            })
        identifier = url.split("/")[-3]
        finalized_ids.append(identifier)
        if identifier == "expired-during-finalize":
            return SimpleNamespace(status_code=409, json=lambda: {"error": "invalid_issuance_state"})
        result = copy.deepcopy(sessions[-1])
        result["authorization"]["status"] = "ready_for_authorization"
        return SimpleNamespace(status_code=200, json=lambda: result)
    monkeypatch.setattr(issuer_app.requests, "post", fake_post)
    monkeypatch.setattr(issuer_app.requests, "get", lambda *a, **kw: SimpleNamespace(
        status_code=200, json=lambda: {"issuances": sessions, "next_cursor": None},
    ))
    client = issuer_app.create_issuer_app(TEST_SETTINGS).test_client()
    page = client.post("/start", data={"issuer": scenario["slug"]})
    status_url = re.search(rb'const statusUrl = "([^"]+)"', page.data).group(1).decode()
    response = client.get(status_url)
    assert response.status_code == 200
    assert finalized_ids == ["expired-during-finalize", "new-wallet"]
    assert response.get_json()["wallet_sessions"][-1]["authorization"]["status"] == "ready_for_authorization"
