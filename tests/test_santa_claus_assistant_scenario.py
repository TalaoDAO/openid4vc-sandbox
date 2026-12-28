import json
from pathlib import Path

import test_issuer_app as issuer
from sandbox import create_sandbox_app
from sandbox_common import SandboxSettings


def test_previous_numbers_remain_reserved():
    previous = json.loads(
        Path(__file__).with_name("santa_previous_scenarios.json").read_text()
    )
    scenarios = issuer._validated_issuers(issuer.ISSUERS)
    for profile, selections in previous.items():
        expected = {} if profile == "eudi_wallet" else dict(enumerate(selections, 1))
        actual = {
            s["test_number"]: s["selection_id"]
            for s in scenarios
            if s["profile"] == profile and (profile != "core" or s["test_number"] <= 17)
        }
        if profile == "core":
            expected[17] = "wallet-companion-declaration:statement-pre-authorized"
        assert actual == expected


def test_retired_santa_routes_and_stale_form(monkeypatch):
    def reject(*args, **kwargs):
        raise AssertionError("Retired Santa links must not initiate an offer")

    monkeypatch.setattr(issuer.requests, "post", reject)
    monkeypatch.setattr(issuer, "fetch_public_json", lambda *args: {})
    client = create_sandbox_app(
        SandboxSettings("local", "https://hub.example", "synthetic")
    ).test_client()
    for path in ("/issuer/core/16", "/issuer/haip/21"):
        assert client.get(path).status_code == 404
    page = client.get("/issuer/").text
    assert (
        "Santa Claus Assistant" not in page
        and "santa_claus_assistant_sd_jwt" not in page
    )
    assert "/issuer/core/17" in page
    result = client.post(
        "/issuer/start",
        data={
            "issuer": "wallet-companion-issuer:santa-claus-assistant-pre-authorized",
        },
    )
    assert result.status_code == 302 and "error=" in result.location
