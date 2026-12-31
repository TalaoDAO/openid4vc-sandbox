# OpenID4VC Sandbox

Version **0.1.9** (29 December 2026).

## PID mdoc with the Digital Credentials API

Use **Verifier → ISO mdoc / DC API** for two signed PID scenarios with Custom APIs 1.4.1:
- [ISO #1](/verifier/iso/1) sends an ISO 18013-7 Annex C reader request only.
- [Auto #2](/verifier/iso/2) offers signed OpenID4VP and ISO in one browser call.
  The selected protocol appears after the Wallet returns. One session accepts one response.

Open **Verifier → HAIP #12** at `/verifier/haip/12`. Prepare the request,
then select **Choose a Wallet** on a supported HTTPS browser. This scenario uses
`haip-verifier-2` and `france-identite-pid-mdoc` from the Custom APIs 1.4.0
guide. Use a test PID. HAIP #5 still tests the EU PID with structured place of birth.

1. Use a Hub with Custom APIs 1.4.0 and authorize the sandbox API Client for
   this Verifier. In the Hub's API Client details, save the exact HTTPS origin
   under Digital Credentials API for each eligible Verifier.
2. Set `SANDBOX_DC_API_ORIGIN` to the external page origin with no path or
   trailing slash. The AWS default is `https://sandbox.openid4vc-hub.com`.
   Locally, use a trusted HTTPS reverse proxy and set the origin explicitly.
   Keep the existing Hub API key on the server. No Hub credentials belong in JS.
3. On success check the PID group, device authentication, session transcript
   and trust in the returned result. Repeat from desktop with a phone when
   supported. Browser cancellation, unsupported devices and protocol errors
   are separate outcomes. After an uncertain submission the app checks GET
   without resubmitting. A manual QR retry creates another session.

Other signed CORE and HAIP scenarios offer an optional DC API button.
Existing QR or Wallet link submissions omit both new fields. Wallet return
confirmation is for the classic flow only. No configuration is provisioned
by visiting a test page.

## Previous versions

The Issuer and Verifier menus now offer CORE, HAIP and DIIP v5. All ETSI
EUDI Wallet scenarios have been retired, including deferred issuance.
The OIDC demos and Reader remain available. Santa Claus Assistant has been retired.
CORE #16 stays reserved. See [the AWS release guide](deploy/AWS_0_1_7.md).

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

## Wallet Companion — personal declarations

[CORE #18–25](docs/COMPANION_ISSUERS.md) use the same eight production Issuers
as Companion. Choose FR, EN, ES, DE, IT, PL or EL for a fictitious rent receipt,
sale, accommodation, recommendation, key handover, mandate, payment receipt
or object return. The Sandbox keeps its own API key. The pre-authorized offer
has no transaction code. Opening the page only previews the example. Starting
the test uses the real Hub. The Hub provides the artwork and enforces the signed
declaration kind. This release adds no Verifier.

## Wallet Companion — Declaration on Honour

- [Issuer CORE #17](https://sandbox.openid4vc-hub.com/issuer/core/17) uses a fictitious
  identity and declaration, the current UTC date and no transaction code.
- [Verifier HAIP #11](https://sandbox.openid4vc-hub.com/verifier/haip/11) requests the
  signed type `statement` under the generic VCT. The title is display text.
  Verification authenticates the credential without proving the declared facts.

See [the scenario guide](deploy/COMPANION_STATEMENT.md) for the existing Hub
configurations, the eight displayed fields and required Sandbox permissions.
These two earlier permissions are separate from the eight 0.1.7 grants.

## BCdiploma enrolment issuance

Issuer HAIP **#20** (`/issuer/haip/20` in the combined sandbox) issues a fictitious
certificate of enrolment using the existing `haip-bcdiploma-issuer` and
`attestation_inscription_sd_jwt`. Provision the catalogue and configuration with
Hub's `scripts/install_bcdiploma_enrollment.py` and its `--attach` option after
checking the existing BCDiploma Business — test client ID and Issuer association.

The external VCT is `https://eudi.bcdiploma.com/vct/attestation-inscription/v1`;
its rulebook is `https://eudi.bcdiploma.com/rulebooks/attestation-inscription/v1`.
The five required synthetic text claims are family_name, given_name,
programme_title, academic_year and institution_name. Transaction code: `123456`.
The preview loads the operator-provided Université de Lille background from Hub
credential metadata; the image is neither generated nor altered by the sandbox.
This test verifies no actual enrolment, email, PID or source attestation and
sends no email. The request creates a real test issuance only when started.
Previous HAIP scenarios 1–19 remain at their existing numbers.

Verifier HAIP **#10** (`/verifier/haip/10`) presents this enrolment credential to
`haip-verifier-2` using `bcdiploma-enrollment-sd-jwt`. Install this presentation
with Hub's `scripts/install_bcdiploma_enrollment_presentation.py` first. The DCQL
query requires the exact enrolment VCT, all five attributes and cryptographic
holder binding. Existing degree verification remains HAIP #9. Verification uses
the existing Application API key and browser-bound result routes.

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
node --test tests/*.test.cjs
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
