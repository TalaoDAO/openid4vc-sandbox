# OpenID4VC Sandbox

Independent component version: **0.1.2** (13 December 2026).

Independent HTTP test client for OpenID4VC Hub and the OIDC Bridge. Includes Issuer,
Verifier, five OIDC application demos and the browser-based proximity mdoc Reader.
Extracted from TalaoDAO/openid4vc-hub at the commit recorded in SOURCE.json.
The runtime does not import Hub modules, open its database, use its Redis or hold
its credential signing keys. Resources and API permissions are managed in Hub.

## Local installation

```bash
cd /home/thierry/openid4vc-sandbox
python3 -m venv .venv
.venv/bin/pip install -r requirements-lock.txt
cp sandbox-secrets.json.example sandbox-secrets.json
chmod 600 sandbox-secrets.json
```

Fill only this application's own API keys and OIDC client settings. Never copy
Hub secrets.json. Existing sandbox-secrets.json is preserved during extraction,
including its local/aws blocks and session secrets. Private SQLite state remains
in sandbox_data/ for this first extraction; do not add it to Git or replace a
live SQLite file by a filesystem copy. Stop the sandbox before moving state.

Start using the existing local callbacks on port 5077:

```bash
MYENV=local HUB_API_BASE_URL=http://192.168.0.65:5000 .venv/bin/python sandbox.py --host 0.0.0.0 --port 5077
```

HUB_API_BASE_URL overrides the historical default Hub address. A .env file is
not loaded automatically: export settings or use the command above. The Hub's
IP must be reachable from your local network. AWS defaults to
https://openid4vc-hub.com. OIDC issuer and callback URLs come from the private
sandbox configuration and are not derived from HUB_API_BASE_URL.

`/health` reports configuration and process availability, not end-to-end Hub
connectivity. Creating an issuance or presentation is an explicit action and
uses real resources and quotas on the configured Hub.

## BCdiploma degree verification

Verifier HAIP **#9** presents a BCdiploma degree completion SD-JWT to the existing
`haip-verifier-2`, using `bcdiploma-degree-sd-jwt`. Provision this configuration
through the Hub's `scripts/install_bcdiploma_presentation.py` before starting.
The editable template requests the five mandatory degree attributes and requires
cryptographic holder binding. Existing Issuer HAIP #17 supplies the fictitious
SD-JWT attestation; grade and ECTS credits are not required for presentation.
No new Verifier, Issuer, API key or trust exception is created by this sandbox.
No complete Wallet journey is claimed.

## Validation

```bash
.venv/bin/python -m pytest -q
node tools/mdoc-web-verifier/test-ble-selection.cjs
node tools/mdoc-web-verifier/test-claim-selection.cjs
node tools/mdoc-web-verifier/test-developer-log.cjs
node --test tests/bridge_demos.test.cjs
```

All Python tests in this repository use synthetic HTTP responses and temporary
OIDC state. They need neither the Hub checkout nor real API keys. Cross-component
contracts that use Hub's isolated database fixtures remain in Hub/tests; run
those with SANDBOX_SOURCE pointing at this checkout (the sibling path is the
default). No runtime PYTHONPATH link between services is needed.

For the original five-application OIDC operator guide see docs/oidc-sandbox/.
Hub administration/provisioning scripts remain in the Hub repository. Pass the
new sandbox configuration path explicitly to those scripts.

## GitHub and AWS

Intended dedicated repository: TalaoDAO/openid4vc-sandbox. Create an empty
repository under that organization (private initially), then push the local main
branch. No remote repository was created automatically. Review Git's staged file
list: configuration, SQLite state, logs, caches and .venv are excluded.
See deploy/AWS_MIGRATION.md. Publication is authorized by the operator; AWS deployment remains separate.
Additional local Wallet acceptance was explicitly waived on 11 December 2026.
Automated tests and a successful health check do not establish a complete Wallet journey.

Reader upstream attribution and license are retained under tools/mdoc-web-verifier/.

The standalone Reader can also be started with `python3 ready.py` (loopback port 8765).
The launcher and OIDC browser tests were recovered from the Hub during the extraction cleanup.

## Identity portrait display

The identity OIDC demos show received `portrait` and `picture` attributes as images
(including nested claims), with the original format, pixel dimensions and decoded
byte size. PNG, JPEG, JPEG 2000 and WebP are supported; JPEG 2000 uses a PNG browser
preview. Technical details replace encoded image strings with these characteristics.
Remote image URLs are not fetched. Preview limits: 8 MB decoded, 16 million pixels;
invalid or unsupported images show a placeholder without failing a valid login.
Age and pseudonymous demos retain their existing restrictions on identity claims.

The Verifier result also displays disclosed portraits from mdoc and SD-JWT claims,
including JPEG 2000, with the same format, dimensions and original byte size.
The complete API JSON is unchanged. Polling loads a separate preview from a
browser-bound sandbox route, which rechecks the Hub result before decoding; the
same-browser confirmation page shows previews after successful result release.
