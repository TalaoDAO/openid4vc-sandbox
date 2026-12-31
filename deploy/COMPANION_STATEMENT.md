> Historical release notes. Sandbox 0.1.10 retires Verifier HAIP #11. Only the CORE #17 issuance scenario remains active.

# Wallet Companion — Declaration on Honour

The two scenarios use the same private Sandbox Application API key for the
selected environment. The Hub owns the resources, signatures, trust decisions
and localized artwork. No new Hub resource or shared Companion key is required.
Internal numbers below are for operator lookup only.

| Sandbox link | Hub service | Configuration sent to the API |
| --- | --- | --- |
| [Issuer CORE #17](https://sandbox.openid4vc-hub.com/issuer/core/17) | 63, `wallet-companion-declaration` | 104, `personal_declaration_sd_jwt` |
| [Verifier HAIP #11](https://sandbox.openid4vc-hub.com/verifier/haip/11) | 15, `haip-verifier-3` | 72, `wallet-companion-personal-statement` |

## Issuance

Only starting the scenario posts to `/api/v1/issuances`. The request uses
issuer-initiated Pre-Authorized Code, no transaction code, and one credential.
The server builds the six fixed claim entries, computing `declared_at` on
each request as the UTC calendar date (DD/MM/YYYY). Alex Example, the
statement and the identity check are simulated. Do not enter real data.

Type 59 and template 71 use the generic
[VCT](https://openid4vc-hub.com/vct/personal-declaration/personal_declaration_sd_jwt).
The Hub configuration requires holder binding, X.509 signing with ES256,
365 days of validity and no status list. The [issuer metadata](https://openid4vc-hub.com/.well-known/openid-credential-issuer/issuer/wallet-companion-declaration)
provides the Complice logo, background and seven locales. Preserve these
resources when adding more uses of the same type. No Rulebook is provisioned.

## Verification

The Sandbox posts the stored configuration identifier to `/api/v1/presentations`.
It never sends a replacement DCQL query or a trust override. The Hub selects
one `dc+sd-jwt` for `attestation`, requires cryptographic holder binding and
requests the exact VCT and the following six paths.

| Claim | Constraint |
| --- | --- |
| `declaration_kind` | Signed value restricted by DCQL `values: ["statement"]` |
| `title` | Display only, any language |
| `author` | One disclosure containing given name, family name and identity assurance |
| `declaration`, `language`, `declared_at` | Required |

A sale, mandate or missing kind must fail even with the same title and VCT.
The browser displays eight fields only for the matching completed and released
result with valid Hub checks and strict trust. It uses text nodes for all
values. Polling, same-browser confirmation, technical details and raw JSON
remain available. Verification does not establish the truth of a declaration.

## Operator checks

Use [the 0.1.6 release procedure](AWS_0_1_6.md) before rollout. Neither viewing
a menu nor running the tests requests an actual credential. A real Wallet run
requires separate authorization. After approval, start CORE #17 and verify the
card and UTC date. Present it to HAIP #11, check the eight fields and inspect
the Hub verification JSON. Test the return flow in the original browser only.

Hub references for independent contract checks are
`schemas/companion/personal-declaration.schema.json`,
`scripts/data/companion-statement-presentation.json`,
`scripts/install_companion_declaration.py`, `scripts/configure_companion_statement.py`,
`tests/test_companion_declaration_issuer.py` and
`deploy/COMPANION_PERSONAL_DECLARATION.md`. The Sandbox does not load these
files. Run Hub tests in the Hub test environment, without invoking installers.

## Release checks on 28 December 2026

- The 39 existing Issuer entries and 17 existing Verifier entries matched
  the normalized 0.1.5 catalogues, including numbering and form IDs.
- 262 Sandbox Python tests and six JavaScript suites passed. Requests with
  synthetic data matched the Application API. The generated UTC claims passed
  the Hub's Draft 2020-12 schema. The two dates around UTC midnight differed.
- Five existing Hub tests passed with temporary keys. An additional isolated
  run covered six signed HAIP cases. Only the statement succeeded. The same
  VCT with a sale, mandate, other kind, omitted kind disclosure or missing
  holder proof failed. The Sandbox polling and return scripts displayed the
  eight fields using the successful test response.
- Public metadata included ES256, JWK binding, seven locales, the Complice
  assets and all three author subfield labels. No live Wallet issuance,
  production configuration change or release to AWS was performed.
