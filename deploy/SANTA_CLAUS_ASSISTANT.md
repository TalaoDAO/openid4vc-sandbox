> Archived in 0.1.7. Both historical Santa routes are retired. Do not replay these steps.

# Santa Claus Assistant — Core #16

Sandbox 0.1.4, 21 December 2026. Scenario URL: `/issuer/core/16` in the
combined sandbox. Existing Core tests 1–15 and HAIP tests 1–20 retain their
positions and policies. The former `/issuer/haip/21` route is no longer available.
The sandbox is maintained independently in `openid4vc-sandbox`, not in the Hub
runtime directory. Its deployment directory is `/opt/openid4vc-sandbox`.

The Core catalogue entry uses the existing HAIP `wallet-companion-issuer`;
its Hub protocol profile is unchanged. This English scenario uses configuration
`santa_claus_assistant_sd_jwt`, Pre-Authorized Code, issuer initiation and no
transaction code. The request completely omits `tx_code`. The only business
claims are the fictitious names `family_name=Example`, `given_name=Alex`.
No PID presentation or email/SMS delivery is involved.

## Prerequisites on the target Hub

1. Install and attach the Hub template to the existing HAIP Wallet Companion
   Issuer, using the Hub guide `deploy/SANTA_CLAUS_ASSISTANT.md` (commit fb6d972).
2. The sandbox's existing API client must already have active access to
   `wallet-companion-issuer` and issuance creation/status permissions. This
   change does not add rights, alter API keys or substitute the Companion key.
   If the current sandbox client lacks access, an operator must configure the
   intended association through the Hub administration before using this test.
3. Keep the existing private `sandbox-secrets.json`; `api_keys.aws` must contain
   the sandbox client's valid AWS key. No key is placed in the browser or source.

The Companion Issuer/client are absent on the inspected local Hub, so this
scenario can only issue against AWS once its prerequisites are satisfied.
No AWS installation, API-access grant or real Wallet issuance is claimed here.

## Deployment and use

After delivering this sandbox release into its existing AWS checkout:

```sh
cd /opt/openid4vc-sandbox
.venv/bin/pytest -q tests
sudo systemctl restart openid4vc-sandbox.service
sudo systemctl is-active openid4vc-sandbox.service
```

Keep the service's existing AWS environment, port 8002, proxy and private
configuration. No Hub restart or database migration is needed for the sandbox.
Open the sandbox's public `/issuer/core/16` page, check the Santa Claus Assistant
card, then start issuance and scan the QR code with a compatible HAIP Wallet.
There is no transaction code to enter. The sandbox shows the existing issuance
status flow. An issuer/configuration/access error means a prerequisite is
missing; the scenario never falls back to another Issuer or model.

The local sandbox can also target AWS using its existing API credentials and
normal launch command with `MYENV=aws` and `HUB_API_BASE_URL=https://openid4vc-hub.com`.
Do not replace an already-running local service just to test the page.

## Checks

Tests use mocked HTTP for both targets. They verify the combined page route and
Hub metadata card, exact existing Issuer/configuration, exactly two name claims,
Pre-Authorized Code, no tx_code in the POST payload, preserved prior numbering
and transaction-code behavior, and no API key in rendered pages. No actual
credential was created by these checks.
