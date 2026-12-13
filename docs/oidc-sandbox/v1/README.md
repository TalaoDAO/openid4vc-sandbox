> Extracted to openid4vc-sandbox. Runtime/config paths below now use the separate checkout.

> The sandbox runtime lives in its independent checkout. Administrative installer
> commands below run from the Hub checkout with an explicit sandbox configuration path.
> Hub provisioning scripts remain in openid4vc-hub; run them there with the new --sandbox-config path.

# OIDC sandbox demonstrations — v1

Status: development, 29 October 2026. This versioned operator guide describes
five external OIDC clients. It does not establish a successful real Wallet test
or an AWS deployment. Keep future incompatible instructions in a new directory.

As of release 1.10.56, the pseudonymous registration option is retired.
The scenario and setup notes below are historical compatibility references for
existing clients, not a currently offered registration option.

Catalogue update, 23 November 2026: `/bridge/` now shows four cards, numbered
01–04: identity, identity with email, age and branded age. The historical
pseudonymous route and existing clients remain available through their direct
URLs, but are no longer linked from the catalogue.

Each card has a **Launch example** button posting directly to that client's
existing `/start` endpoint. The repeated identity panel below the catalogue is
removed; `#login` still targets the identity card. Branded age also offers a
popup from its card. The four forms have distinct browser cookies and CSRF
tokens; redirect launch works without JavaScript. Loading the catalogue only
prepares these forms and does not start a verification. JavaScript keeps each
form's status and double-submit protection independent.

Each card and its login panel explains passkeys. For identity clients, the text
is conditional on bridge activation: PID then passkey at sign-up, passkey on
return visits, and a fresh PID for a new application or a policy requiring it.
Passkey-only UserInfo contains `sub` without identity attributes. The email
scenario requires a fresh PID on every login; both age scenarios use a fresh
Wallet proof without a passkey. The sandbox does not read private bridge settings.
Deploy `test_bridge_app.py` with `sandbox_data/static/css/bridge-demos.css` and
`sandbox_data/static/js/bridge-demos.js`, then restart the sandbox. No client,
secret, scope or schema change is required. The 72 Python client/isolation tests
and JavaScript checks pass with simulated providers. Browser preview remains
unavailable; no production deployment or real Wallet login was performed.

## Five applications

| Scenario | Sandbox URL | Callback path | Requested scopes |
| --- | --- | --- | --- |
| Identity | `/bridge/` | `/bridge/callback` | `openid profile` |
| Pseudonymous authentication | `/bridge-pseudonymous/` | `/bridge-pseudonymous/callback` | `openid` |
| Identity and contact email | `/bridge-email/` | `/bridge-email/callback` | `openid profile email` |
| Age 18+ | `/bridge-age/` | `/bridge-age/callback` | `openid age_verification` |
| Branded age 18+ | `/bridge-age-branded/` | `/bridge-age-branded/callback` | `openid age_verification` |

`/bridge/` includes the four-card catalogue and retains the original identity
entry point. Each application has a different Client ID, exact callback,
signed browser cookie, session key and encrypted temporary SQLite file in
`sandbox_data/`. PID clients sharing a callback hostname can still share a
pairwise subject. Contact email is independently verified by the bridge after
PID validation; it is not certified by the PID issuer.

The age applications validate boolean `age_over_18=true` in the signed ID Token
and UserInfo. They display no name, birthday, email or subject, even if a broken
provider sends additional identity fields. Details are collapsed by default;
identity and pseudonymous demos show the validated subject plus their authorized
business attributes, but no raw tokens or nonce. Age demos continue to hide sub. Diagnostic downloads remain browser-bound and redact values.

The branded example uses **Northstar Events**, a fictional company, with a local
PNG logo and purple colour. Its application shell and the bridge login page are
different pages. The initial bridge presentation is stored on the client, not
accepted from authorization URL parameters. Subsequent administrator changes to
the bridge presentation do not rename the fictional sandbox application shell.

## Return to the entry site

The same five demo pages support both entry sites; they are not duplicated.
Wallet Connectors uses `/bridge/?entry=connectors#login`, and the sandbox home
uses `/bridge/?entry=sandbox`. Cards, the catalogue link and retry/new-login
links keep the selected entry. Without an entry (including an invalid or
ambiguous value), the return defaults to the sandbox. Exactly one entry-site
return link is shown; the catalogue also omits its redundant self-link.

`entry` accepts only `connectors` or `sandbox`. It selects navigation, not an
OIDC permission or authentication result. The selection is saved in the
browser-bound encrypted OIDC transaction, then in a popup's encrypted result.
Callbacks and result pages ignore query attempts to replace that snapshot.
Each tab/transaction can therefore retain its own entry without a shared
navigation cookie. No callback URL, client registration or credential JSON is
changed. The popup message still contains only its completion references.

Return links are fixed: `/` for the sandbox; `http://192.168.0.65:5093/` for the
local Wallet Connectors home; `https://wallet-connectors.com/` on AWS. Neither
Referer nor `return_to` nor a supplied URL chooses a destination. Cancelling
on the bridge still follows the existing OIDC callback; the sandbox's cancelled
result then offers the correct return to the entry site. Restart the sandbox
and deploy the updated Hub home button together. No migration or client
recreation is required; old in-flight transactions without entry
return to the sandbox safely.

## Independent processes and local ports

These are separate commands in separate terminals. Neither launches the other.
The sandbox imports no Hub or bridge runtime and uses only HTTP OIDC endpoints.

Prepare the isolated bridge once (from `eudi-oidc-bridge/`):

```bash
.venv/bin/python dev_integration.py --prepare-only
```

This uses `.local/integration-preview/bridge-secrets.json`, PostgreSQL
`eudi_oidc_bridge_preview` on local 5544, a separate Redis prefix and bridge
cookie. Existing 5066 storage is preserved; no Hub migration is involved.

From `eudi-oidc-bridge/`:

```bash
python bridge.py
```

With that prepared local configuration, the unqualified command selects
**5076**, with source reloading and no debugger. An explicit `--config` or
`--port` retains the operator's choice. Production/default installations without
this prepared local development configuration retain 5066. Gunicorn imports
and `aws_wsgi:app` do not select the preview.

From the repository root, prepare the five clients while the bridge is running:

```bash
.venv/bin/python scripts/create_bridge_demo_clients.py \
  --target local \
  --bridge-config eudi-oidc-bridge/.local/integration-preview/bridge-secrets.json \
  --sandbox-config ../openid4vc-sandbox/sandbox-secrets.json \
  --sandbox-origin http://127.0.0.1:5077 \
  --admin-url http://127.0.0.1:5076 \
  --pid-policy haip-pid-mdoc \
  --age-policy proof-of-age-mdoc \
  --prefix local-sandbox-demo
```

Review the dry-run, then repeat with `--apply`. Policy names above were checked
in the local preview; they are not promises about another environment. Replace
the two policy arguments with `--list-policies` to list available references.
The script creates new public clients with mandatory PKCE, not client secrets.
New clients receive the Custom quota policy: daily unlimited, 100 active logins, 60 starts/minute/client and 10 starts/minute/IP/client. Repeated execution keeps
matching clients and any administrator-edited presentation/quotas. It refuses
conflicting callbacks, scopes, disabled or archived clients. It never rotates,
updates, deletes or reuses the two original client registrations.

It saves `oidc_bridge_demos.local` without replacing `oidc_bridge`,
`oidc_bridge_email`, API keys or AWS settings, and makes a private backup.
Each application gets independent random session key material. The sandbox
prefers these new configurations to the legacy ones; removing the explicit
`oidc_bridge_demos.local` block restores legacy selection after a restart.

Then, independently:

```bash
python sandbox.py
```

With the local demo block installed, this command listens on **5077** and
reloads local Python changes without a debugger. Open
**http://127.0.0.1:5077/bridge/**. Without local demo configuration it retains
5055; AWS retains 5055. An explicit local port must match the registered demo
callbacks. No occupied-port fallback changes the issuer or callback silently.
Do not start the optional downloaded Python starter on 5077 while this sandbox
is running: it is an alternative relying party, not a sandbox component.

### Local administrator points to the same bridge

The Hub administrator is a third, independently launched process (`python
main.py`). It must query the same bridge that holds the clients:

```bash
.venv/bin/python scripts/configure_bridge_admin.py \
  --bridge-config eudi-oidc-bridge/.local/integration-preview/bridge-secrets.json \
  --hub-config secrets.json --environment local \
  --bridge-url http://127.0.0.1:5076
```

Back up private settings, review the dry-run and repeat with `--apply`, then
restart the Hub. Its local debugger reload also watches `secrets.json` after
the first code restart. A console still showing the two old clients is often
querying 5066, not the preview database on 5076; verify the private pairing.
Never merge the databases or copy client secrets to fix this mismatch.

## Administrator-controlled presentation

In **Security & API → OIDC Bridge Clients → Edit OIDC Client → Login page
appearance**, change the display name, colour and uploaded PNG/JPEG logo.
Select **Save Client**. An empty upload preserves the current logo; **Remove
current logo** deletes it. Unchecking **Enable custom appearance** returns to
the standard bridge page while retaining the saved logo for later use.

The same feature is available on AWS after deployment. It is independent of
the local-only starter/code-generator preview flag. Both public signup forms also offer optional branding, using the same validation and unchanged plugin JSON. Administrator forms retain
Hub authentication and CSRF. The bridge private API validates the presentation
and optimistically checks the client revision. A save follows the normal client
revision rules and invalidates outstanding transactions/codes; it does not
change Client ID, secret, scopes or callback when those fields are unchanged.

Private creation/update accepts optional `presentation`:

```json
{
  "enabled": true,
  "display_name": "Northstar Events",
  "color": "#743bd2",
  "remove_logo": false
}
```

Optional `logo` is base64 of at most 64 KB of PNG/JPEG (not a URL). Images are
bounded to 1024 pixels, decoded, stripped of metadata, resized to at most 192
pixels and re-encoded as PNG. Only a strict hex colour is interpolated in CSS.
Omitting the entire presentation preserves it. Private detail returns
`has_logo`, not the image or developer contacts. Public presentation assets
expose no developer contact fields. Presentation is encrypted in the existing
bridge-owned contact record; no schema migration is required, and saving it
never invents an email proof or document acknowledgement.

The real callback hostname stays visible and branding is explicitly described
as application-supplied, not certified. The standard EUDI Wallet logo and
Privacy/Terms links remain present.

## Redirect and popup

The branded demo offers normal navigation and a popup using the same registered
callback. Authorization Code exchange, PKCE, signature, issuer, audience, nonce,
expiry, optional access-token binding and UserInfo subject checks remain on the
server. The popup sends only a random correlation and random result reference;
no code, state, token or identity values cross `postMessage`.

The parent checks exact origin, popup source and correlation, then navigates to
its own browser-bound result resource. A completion message is not proof of
login. Results are encrypted in sandbox-owned SQLite and expire after 600
seconds; they cannot be read from another browser/application. If popup opening
is blocked, the demo falls back to a same-window POST. Closing/expiry removes
listeners and re-enables the buttons. A lost opener can use the callback's
same-origin result link.

Buttons prevent repeated submissions. The demo clients use Custom with dedicated client budgets. The independent limit of three active browser transactions remains enforced. Closing
a QR tab does not cancel it: use **Cancel and return to application**, now above the QR/preparation area, or wait
for expiry (PID/age normally 300 seconds). The active-login quota error page shows one **Cancel previous attempts** button and a short message, without a technical list or a second return button. Its browser-bound, encrypted, five-minute recovery record snapshots only that browser’s earlier attempts. A CSRF-protected POST cancels them, releases their leases and returns `error=access_denied` with the latest rejected request’s state to its validated application. A transaction being processed can require a brief retry; no GET performs cancellation. The email stage can extend the TTL.
The demo clients have no daily limit. Consumption counters are still maintained; failed/abandoned attempts count. Global/browser and Token/email protections remain enforced. Changing a profile does not clear old transactions or counters.

## AWS deployment and client creation

Deploy the checkout including `test_bridge_app.py`, `sandbox.py`, the demo CSS,
JS and PNG, the operator script, administrator templates/routes and bridge
runtime files. Install the existing requirements in each service's own venv.
No Hub Alembic migration or bridge schema upgrade is introduced by this feature;
the bridge schema remains 7. Do not initialize an existing database.

Restart the bridge and Hub after deploying their code. The bridge must serve
the new private `presentation` field before the installer
runs. Public Nginx must keep `/internal/` blocked; the script is run on AWS using
the loopback API, not through the public domain.

Two launchers are ready for the existing environments. They use the configured
`self_service.policy_id` and `age_policy_id` from **that environment**, verify
them against the private API inventory and print the chosen references. They
never choose an arbitrary policy. To override either, pass `--pid-policy` or
`--age-policy` explicitly. Missing/mismatched references fail without creation.

After deploying/restarting the updated bridge on AWS, from the checkout:

```bash
sudo bash deploy/create_bridge_demo_clients_aws.sh
sudo bash deploy/create_bridge_demo_clients_aws.sh --apply
sudo systemctl restart openid4vc-sandbox
```

The first command is dry-run; review it before the second. The five public
OIDC clients use Custom. Existing clients/edited quotas are preserved on rerun.
The private sandbox JSON is backed up before atomic modification; file owner
and 0600 permissions are preserved. No new Hub Application API key is generated:
the bridge continues using its existing dedicated HTTP access to its Verifiers.

Local equivalent, with the independent preview bridge already running:

```bash
bash deploy/create_bridge_demo_clients_local.sh
bash deploy/create_bridge_demo_clients_local.sh --apply
```

These launchers do not start/stop bridge.py, sandbox.py or systemd services.
They accept `--list-policies` and other options from the underlying Python CLI.
Do not use the local launcher/configuration on AWS.

The checked-in login Nginx example now permits 128 KB request bodies for the
multipart signup (image maximum remains 64 KB; ordinary Flask endpoints retain
their 32 KB limit). If the active AWS login vhost still has `client_max_body_size
32k`, update it to `128k`, back it up, run `sudo nginx -t` and then reload Nginx.
Otherwise larger valid logos will fail with HTTP 413 before reaching Flask.
This repository edit does not modify the active AWS configuration.

For the expanded/manual commands, from `/opt/openid4vc-hub`:

```bash
sudo systemctl restart eudi-oidc-bridge openid4vc-hub
curl -sS --fail --retry 8 --retry-all-errors --retry-delay 1 \
  https://login.openid4vc-hub.com/health

sudo /opt/eudi-oidc-bridge/.venv/bin/python scripts/create_bridge_demo_clients.py \
  --target aws \
  --bridge-config /opt/eudi-oidc-bridge/bridge-secrets.json \
  --sandbox-config /opt/openid4vc-sandbox/sandbox-secrets.json \
  --sandbox-origin https://sandbox.openid4vc-hub.com \
  --admin-url http://127.0.0.1:5066 \
  --list-policies
```

Choose the returned PID and age policy IDs explicitly; then run, replacing the
two placeholders (not copying the local IDs without checking):

```bash
sudo /opt/eudi-oidc-bridge/.venv/bin/python scripts/create_bridge_demo_clients.py \
  --target aws \
  --bridge-config /opt/eudi-oidc-bridge/bridge-secrets.json \
  --sandbox-config /opt/openid4vc-sandbox/sandbox-secrets.json \
  --sandbox-origin https://sandbox.openid4vc-hub.com \
  --admin-url http://127.0.0.1:5066 \
  --pid-policy PID_POLICY_ID \
  --age-policy AGE_POLICY_ID \
  --prefix sandbox-demo
```

Review the five callbacks, then repeat with `--apply`. Ensure the sandbox's real
public origin is the one supplied. The script preserves private configuration
ownership (including when run with sudo), permissions 0600 and existing fields.
Do not publish its private backup. The two new SQLite stores require the same
sandbox user/directory write permissions and systemd `ReadWritePaths` as the
existing two stores; do not chmod 0777 or recursively chown the checkout.

```bash
sudo systemctl restart openid4vc-sandbox
sudo systemctl status eudi-oidc-bridge openid4vc-sandbox --no-pager
```

Verify all five cards, each exact callback, PID/email/age results, denial,
wrong-browser rejection, replay, popup blocked/closed, and administrator logo
changes with a **new** login. Readiness/HTTPS/automated tests are not a complete
Wallet test. SMTP must be enabled for the email demo. A 502 immediately after
service restart can be transient; inspect readiness before concluding migration
failure. New administrative client creation uses the existing registration
notification mechanism; the script never prints token/contact credentials.

## Rollback

Keep the private backup. Restore only the intended `oidc_bridge_demos` target
block or remove it to select legacy clients; restart the sandbox. New clients
remain registered for review and are not automatically archived. Do not restore
an entire old file over unrelated later changes.

For local administration, run `configure_bridge_admin.py` with the original
`eudi-oidc-bridge/bridge-secrets.json` and loopback 5066, reviewing dry-run before
`--apply`; restart the Hub. To disable the local registration/code-generator
experiment, run `dev_integration.py --classic --prepare-only`. Client branding
is independently disabled per client in administration. No database downgrade,
reset, key replacement or automatic port takeover is part of rollback.

References: [OIDC Core 1.0](https://openid.net/specs/openid-connect-core-1_0.html)
and [postMessage origin/source checks](https://developer.mozilla.org/en-US/docs/Web/API/Window/postMessage).

## Pseudonymous test — 1.10.4

The fifth scenario requests `openid` only and uses a dedicated public OIDC
client with no secret and mandatory PKCE S256. The sandbox still checks the ID
Token signature, issuer, audience, expiry, nonce, access-token hash if present,
one-time browser-bound state and UserInfo subject matching. In addition it:

- rejects extra ID Token claims outside an explicit set of protocol fields;
- requires UserInfo to contain exactly `sub`, matching the signed token;
- fails on identity/email/age or arbitrary extra user attributes instead of
  silently filtering them out and reporting success;
- since 1.10.5, displays the real validated `sub` in the result, ID Token claim
  subset and UserInfo, as requested by the operator. Identity and identity/email
  demos do the same. Raw ID/access tokens and nonce stay hidden; diagnostic
  traces still exclude subject/attribute values. Age demos never show sub.

The bridge still verifies the PID internally. Subjects can be stable and shared
by clients with the same callback hostname; this does not claim unlinkability
between such applications, anonymity to the bridge or a guaranteed legal identity.

### Local client (created)

Client ID: `local-sandbox-demo-pseudonymous`; issuer: `http://127.0.0.1:5076`;
callback: `http://127.0.0.1:5077/bridge-pseudonymous/callback`.
The explicit preview `self_service.policy_id` was used without modifying that
policy or its Hub Verifier. Existing four demo configurations and other sandbox
settings were preserved; a 0600 settings backup was created. The new session key
is private under `oidc_bridge_demos.local.pseudonymous`, not in this guide.
Open **http://127.0.0.1:5077/bridge-pseudonymous/** after starting `python sandbox.py`.
Creation/configuration checks do not establish a completed real Wallet login.

The existing installer can add just this scenario:

```bash
.venv/bin/python scripts/create_bridge_demo_clients.py \
  --target local \
  --bridge-config eudi-oidc-bridge/.local/integration-preview/bridge-secrets.json \
  --sandbox-config ../openid4vc-sandbox/sandbox-secrets.json \
  --sandbox-origin http://127.0.0.1:5077 \
  --admin-url http://127.0.0.1:5076 \
  --prefix local-sandbox-demo \
  --use-configured-policies \
  --scenario pseudonymous
```

Dry-run first; append `--apply` only to create a missing client and save its
sandbox configuration. Repeating the command keeps a matching client and session
key. Selected-only provisioning preserves every other `oidc_bridge_demos` entry,
even if it has a different prefix. It needs no age policy or branded logo.
A conflicting/disabled/archived client or explicit override is refused before
writing anything; no existing client/secret/quotas are updated or rotated.

### AWS creation (prepared only)

Deploy `sandbox.py`, `test_bridge_app.py`, the updated installer and this wrapper
with the existing sandbox assets/dependencies. Run the wrapper **on the bridge
host**; it uses only the authenticated private loopback HTTP API for registration.
The operator may use sudo because the private bridge config is owned by
`eudi-bridge`. The script preserves the sandbox config owner/group and mode 0600,
creates a private backup and never prints tokens or session secrets.

```bash
cd /opt/openid4vc-hub
sudo -n bash deploy/create_pseudonymous_sandbox_client_aws.sh
```

Review the PID policy, new Client ID `sandbox-demo-pseudonymous`, callback
`https://sandbox.openid4vc-hub.com/bridge-pseudonymous/callback`, and planned
creation. `--use-configured-policies` selects only the already configured
`self_service.policy_id` and validates its PID purpose; no local policy ID is
copied to AWS. If this reference is absent, inspect `--list-policies` and supply
an explicitly approved `--pid-policy ID`. The selected-only scenario does not
require `age_policy_id`. Do not change a policy to bypass a failure.

Then apply explicitly:

```bash
sudo -n bash deploy/create_pseudonymous_sandbox_client_aws.sh --apply
```

Restart only the actual sandbox service for its existing deployment (inspect its
unit name; do not guess it). No Hub/bridge schema migration or restart is required
by the new scenario. Visit `/bridge/` and `/bridge-pseudonymous/`, then test a real
Wallet: subject-only success, denial, replay rejection and wrong-browser behavior.
The automated tests use simulated providers and do not prove real Wallet success.
The AWS client has **not** been created by the local work described here.

Validation for this addition: 71 sandbox/provisioning/isolation/launch tests pass,
plus the bridge's subject-only signed-token/UserInfo test (72 focused tests in
all). A live local Discovery/start check confirmed `scope=openid`, the new Client
ID/exact callback and PKCE S256. The five-card catalogue and new screen returned
HTTP 200 and the screen was visually inspected. Existing sandbox settings were
compared with the private pre-creation backup: the only new configuration was
`oidc_bridge_demos.local.pseudonymous`. No real Wallet result or AWS execution is
claimed by these checks.

### Subject display — 1.10.5

The validated `sub` is now visible in successful identity, identity/email and
pseudonymous results, including the technical claim/UserInfo subsets. This is a
sandbox display change only: client scopes, subject generation and matching,
PKCE, signature/nonce checks and subject-only rejection of extra attributes are
unchanged. Age results and diagnostic downloads still exclude subject values.
These scenarios use the direct callback response, without storing the subject in
the sandbox result SQLite table (popup results remain restricted to branded age).
Deploy `test_bridge_app.py` and restart the sandbox; no client recreation,
Hub/bridge migration or bridge restart is required.

### Identity attributes — 1.10.6

Identity results display all returned verified DCQL attributes, including
`birthdate`, `nationalities` and `pid_claims`, in ID Token/UserInfo details.
Pseudonymous results remain subject-only. See
[section 14 of the public bridge guide](https://wallet-connectors.com/api/docs/bridge.html#14-identity-attribute-names)
for the current claim names and portrait handling in ID Token and UserInfo.


## PID puis passkey — pilote HTTPS 1.10.55

Le bridge dispose d'un parcours optionnel commun aux clients OIDC : inscription
par PID suivie d'une passkey obligatoire, puis reconnexion par passkey. La sandbox
continue d'utiliser Authorization Code + PKCE ; elle n'implémente pas WebAuthn.
Après activation du client identité, `/bridge/` permet de vérifier la continuité
du `sub`. Une connexion passkey seule renvoie `sub` sans ancien profil PID.
Les clients demandant email exigent encore le PID ; l'âge seul est exclu.

Pour la migration **bridge 9 → 10**, l'activation et le cas d'un PID déjà utilisé,
suivre [la procédure HTTPS](../../../eudi-oidc-bridge/PASSKEYS.md#https-sandbox-deployment).
La section AWS historique de ce document décrit l'installation d'origine, pas
le niveau de schéma nécessaire aux passkeys. Ne pas relancer la création des
clients, ne pas remplacer leurs secrets, ni effacer les comptes pour ce test.

Ce pilote reste à déployer et à tester avec un Wallet réel. Les preuves locales
portent sur des PID synthétiques et des authentificateurs virtuels.
