from types import SimpleNamespace

import pytest

import sandbox_deferred as worker
import test_issuer_app as issuer_app
from tests.test_issuer_test_app import TEST_SETTINGS


@pytest.mark.parametrize("profile", ["core", "haip", "eudi_wallet"])
def test_deferred_scenario_starts_worker_with_pre_authorized_por(monkeypatch, profile):
    scenario = next(s for s in issuer_app.ISSUERS
                    if s["profile"] == profile and s.get("deferred_delay_seconds"))
    calls = []
    workers = []

    def post(url, **kwargs):
        calls.append(kwargs["json"])
        return SimpleNamespace(status_code=201, json=lambda: {
            "issuance_id": "deferred-test", "qr_code_content": "openid-credential-offer://test"})

    monkeypatch.setattr(issuer_app.requests, "post", post)
    monkeypatch.setattr(issuer_app, "start_deferred_decision_worker",
                        lambda *args, **kwargs: workers.append((args, kwargs)))
    client = issuer_app.create_issuer_app(TEST_SETTINGS).test_client()
    response = client.post("/start", data={"issuer": scenario["selection_id"]})
    assert response.status_code == 200
    assert calls[0]["grant_type"] == issuer_app.PRE_AUTHORIZED_CODE_GRANT
    assert calls[0]["credentials"] == [{
        "credential_configuration_id": "proof_of_residence_sd_jwt_deferred",
        "claims": issuer_app.PROOF_OF_RESIDENCE_CLAIMS,
    }]
    assert calls[0]["tx_code"]["value"] == "123456"
    assert workers == [((TEST_SETTINGS, "deferred-test"), {"delay_seconds": 30})]
    assert TEST_SETTINGS.api_key.encode() not in response.data


def test_worker_waits_thirty_seconds_after_pending_not_offer_creation(monkeypatch):
    clock = [0]
    decisions = []
    monkeypatch.setattr(worker.time, "monotonic", lambda: clock[0])
    monkeypatch.setattr(worker.time, "sleep", lambda seconds: clock.__setitem__(0, clock[0] + seconds))

    def get(url, **kwargs):
        return SimpleNamespace(status_code=200, json=lambda: {
            "status": "in_progress", "credentials": [{
                "item_id": 42, "deferred_status": "pending" if clock[0] >= 12 else None,
            }],
        })

    def post(url, **kwargs):
        decisions.append((clock[0], url, kwargs))
        return SimpleNamespace(status_code=204)

    monkeypatch.setattr(worker.requests, "get", get)
    monkeypatch.setattr(worker.requests, "post", post)
    worker._run_deferred_decision(TEST_SETTINGS, "test", 30)
    assert len(decisions) == 1
    assert decisions[0][0] == 42
    assert decisions[0][1].endswith("/issuances/test/credentials/42/decision")
    assert decisions[0][2]["json"] == {"decision": "ready"}


@pytest.mark.parametrize("status", ["completed", "failed", "expired"])
def test_worker_stops_for_terminal_session(monkeypatch, status):
    monkeypatch.setattr(worker.requests, "get", lambda *a, **kw: SimpleNamespace(
        status_code=200, json=lambda: {"status": status}))
    monkeypatch.setattr(worker.requests, "post", lambda *a, **kw: pytest.fail("Unexpected decision"))
    worker._run_deferred_decision(TEST_SETTINGS, "test", 30)
