"""Run from the sandbox root via stdin. No offers, presentations or ACL changes."""

import requests

from sandbox_common import SandboxSettings, api_headers, hub_url


def check(settings):
    # Hub 1.10.126 checks resource permissions before either validation error.
    # An empty batch is rejected before admission, an invalid TTL before reservation.
    probes = (
        (
            "Issuer 63",
            "issuances",
            {"issuer": "wallet-companion-declaration", "credentials": []},
            "credentials must be a non-empty array",
        ),
        (
            "Verifier 15",
            "presentations",
            {
                "verifier": "haip-verifier-3",
                "presentation_configuration_id": "wallet-companion-personal-statement",
            },
            "invalid_expires_in",
        ),
    )
    ok = True
    with requests.Session() as http:
        http.trust_env = False
        for label, route, payload, expected in probes:
            response = http.post(
                hub_url(settings, "/api/v1/" + route),
                headers=api_headers(settings),
                json={**payload, "expires_in": -1},
                allow_redirects=False,
                timeout=settings.request_timeout,
            )
            try:
                error = response.json().get("error")
            except (ValueError, AttributeError):
                error = None
            if response.status_code == 400 and error == expected:
                print(label, "access OK")
            elif response.status_code == 403 and error == "forbidden":
                print(label, "access denied (403)")
                ok = False
            else:
                print(label, "inconclusive, HTTP", response.status_code)
                ok = False
    return ok


if __name__ == "__main__":
    settings = SandboxSettings.from_environment(
        hub_api_base_url="https://openid4vc-hub.com"
    )
    if settings.target != "aws":
        raise SystemExit("Set MYENV=aws to check the sandbox AWS key")
    try:
        if not check(settings):
            raise SystemExit("Check sandbox permissions with the Hub operator")
    except requests.RequestException:
        raise SystemExit("Cannot reach the Hub") from None
