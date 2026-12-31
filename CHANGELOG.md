# Changelog

## 0.1.10 — Retire Verifier HAIP #11 (2026-12-31)

- Remove the declaration verification scenario and its display. Reserve its URL and form ID 21. Keep Issuer CORE #17, Verifier HAIP #12 and both ISO tests unchanged.

## 0.1.9 — ISO mdoc and automatic choice (2026-12-29)

- Add ISO Annex C and dual signed PID requests. Keep HAIP #12 unchanged.

## 0.1.8 — Digital Credentials API (2026-12-29)

- Add HAIP Verifier #12 for PID mdoc. Enable optional signed DC API on eligible cases. Preserve QR and Wallet links, scenario numbers and HTTP-only access.

## 0.1.7 — Wallet Companion personal declarations (2026-12-28)

- Add Issuer CORE #18–25 on existing Companion Issuers 80–87. Support seven
  languages per example, localized Hub cards, UTC dates and an inclusive mandate.
- Retire Santa Claus Assistant and reject stale selections. Reserve CORE #16.
  Keep the declaration on honour at #17 and all other scenario numbers stable.
- Add an AWS rollout check for the eight Issuers. No Verifier changes, new
  signing keys, templates or changes to the Companion client.

## 0.1.6 — Wallet Companion declaration on honour (2026-12-28)

- Append Issuer CORE #17 and Verifier HAIP #11 without moving any previous
  links or form IDs. Use the existing Hub resources and Sandbox API key.
- Generate the fictitious statement with a UTC date and no transaction code.
  Preserve the Hub artwork, localization and the complete author disclosure.
- Render eight fields alongside the technical response. Require the signed
  statement kind, holder binding and strict verification before displaying success.
- Check both Hub permissions before deployment. No access changes are applied.

## 0.1.5 — Retire ETSI EUDI Wallet scenarios (2026-12-28)

- Remove all ETSI EUDI Wallet issuance and verification scenarios, including
  deferred issuance. Retired links return 404. Stale forms cannot start
  sessions. Keep other scenario numbers, form IDs and OIDC demos intact.

- Move Santa Claus Assistant from Issuer HAIP #21 to Core #16. Keep the existing
  Wallet Companion Issuer, credential configuration and issuance payload.
  Previous Core scenarios 1–15 and HAIP scenarios 1–20 retain their numbers.

## 0.1.4 — Santa Claus Assistant (2026-12-21)

- Append Issuer HAIP #21 using the existing Wallet Companion Issuer and the
  Santa Claus Assistant SD-JWT configuration. All previous test numbers remain.
- Pre-Authorized Code without tx_code; two fictitious English name claims only.
  Existing scenarios retain their transaction-code policies.
- Reuse the sandbox API key and Hub metadata; no new Issuer, credentials or
  permissions are provisioned. The API client must already have Companion access.

## 0.1.3 — BCdiploma enrolment (2026-12-16)

- Append Issuer HAIP #20 for certificate of enrolment SD-JWT on the existing
  haip-bcdiploma-issuer; preserve scenarios 1–19, including Eileen Collins #19.
- Use five synthetic mandatory claims, pre-authorized code and transaction code
  123456. Show the supplied Université de Lille card through Hub metadata.
- Append Verifier HAIP #10 on haip-verifier-2 using bcdiploma-enrollment-sd-jwt;
  require the exact enrolment VCT, five claims and Wallet holder binding.
  Preserve degree verification #9 and existing browser-bound result access.
- No Hub imports, database access, signing keys or new API credentials.
  No actual enrolment, source attestation, email or PID verification is claimed.
- 255 Python tests pass with mocked HTTP and synthetic data; no real issuance.

## Unreleased — retrait des scénarios France Identité (2026-12-14)

- Retirer les deux scénarios de compatibilité PID mdoc France Identité des
  catalogues Issuer Core et HAIP. Les scénarios HAIP suivants sont renumérotés
  de 15 à 19. Retirer aussi les trois scénarios Verifier France Identité de
  Core et HAIP, y compris Bridge / Code Confiance, et renuméroter le catalogue.

## Unreleased — Verifier portrait preview (2026-12-13)

- Display disclosed portraits in the Verifier polling result and same-browser
  confirmation page, including nested mdoc and SD-JWT claims. Show original format,
  dimensions and byte size; convert JPEG 2000 to PNG for the browser.
- Share the bounded raster decoder with OIDC demos. Keep complete API JSON intact;
  portrait previews require the original browser and successful Hub result release.

## Unreleased — OIDC portrait preview (2026-12-13)

- Display validated identity portrait/picture claims as raster images, with original
  format, dimensions and decoded byte size. Convert JPEG 2000 to PNG for browser
  preview and replace encoded image strings with metadata in technical details.
- Bound preview sizes; unsupported images do not interrupt authentication. No
  remote image fetch. Age and subject-only privacy checks remain unchanged.

## 0.1.2 — 2026-12-13

- Point the local Hub API at 192.168.0.65:5000 and return to the independent
  Wallet Connectors site at 192.168.0.65:5093.
- Preserve all five OIDC client IDs, issuers, exact callbacks and browser state.
  Validate sandbox/Bridge roundtrips with approval and cancellation.
- No database, key, API contract or production callback changes.
  See deploy/BRIDGE_EXTRACTION_RELEASE.md for rollout and validation.


## Unreleased — extraction tooling cleanup (2026-12-12)

- Add Verifier HAIP #11 for the BCdiploma degree completion SD-JWT, using the
  existing haip-verifier-2 and the dedicated bcdiploma-degree-sd-jwt presentation.
  Preserve previous scenario numbers; resources remain managed by the Hub.

- Recover the standalone Reader launcher and five OIDC browser tests from Hub.
- Document running those tools from this independent checkout and distinguish
  local companion configuration paths from absolute AWS paths.
- No runtime, secret, callback, database or API-contract change. Component
  version remains 0.1.1; deployment is independent of the Hub cleanup.

## 0.1.1 — 2026-12-11

- Add Issuer HAIP #20: Eileen Collins PID mdoc with a JPEG 2000 portrait,
  preserving the existing first 19 scenarios and the original HAIP #14.
- Reuse the existing single-credential Issuer and external Application API.
  Include the JP2 fixture, provenance notes and two automated scenario tests.
- This fictitious test scenario creates no Hub resource or signing material.
  No complete Wallet journey is claimed.

## 0.1.0 — 2026-12-11

- Extract the existing Issuer, Verifier, OIDC demonstrations and mdoc Reader
  from OpenID4VC Hub into an independently versioned HTTP client.
- Preserve the existing external Application API contract documented in Hub
  API.md (1.3.8), protocol endpoints, callbacks and resource ownership.
- Use a separate Python environment; keep private configuration and SQLite
  state outside Git. Hub administrative provisioning tools stay in Hub.
- Accept an explicit HUB_API_BASE_URL for local launch without editing secrets.
- Initial extraction checks: 219 Python tests and three Reader JavaScript suites
  passed. The existing local API key was accepted by Hub's public health API.
- Additional local Wallet acceptance was waived by the operator; a complete
  Wallet journey is not claimed. AWS migration is pending and must precede
  removal of the old sandbox runtime from the Hub deployment.
