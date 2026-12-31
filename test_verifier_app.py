"""Standalone OIDC4VP test application for openid4vc-hub.

The application exposes up to twenty-three fixed presentation use cases, calls the Hub
client API, displays the Wallet invocation QR code, polls the presentation
status and shows the complete normalized data returned by the Hub.
"""

from __future__ import annotations

import argparse
import base64
import binascii
import hashlib
import json
import secrets
import time
from urllib.parse import parse_qs, urlsplit

import requests
from flask import (
    Blueprint,
    Flask,
    abort,
    jsonify,
    redirect,
    render_template_string,
    request,
    session,
    url_for,
)

from sandbox_images import present_identity_images

from sandbox_common import (
    SandboxSettings,
    api_headers,
    decode_compact_jwt_json,
    fetch_public_text,
    fetch_public_text_post,
    hub_url,
    is_smartphone_request,
    pretty_json,
    qr_data_uri,
    response_json_or_text,
    scenario_number,
)

STATEMENT_CONFIGURATION = "wallet-companion-personal-statement"

# Numéros du menu : ils repartent à #1 pour chaque profil.
# Garder ces commentaires synchronisés lors d’un ajout ou déplacement de test.
USE_CASES = (
    # Verifier CORE #1
    {
        "name": "Proof of residence",
        "profile": "core",
        "description": "Request the fixed Proof of Residence SD-JWT claims.",
        "verifier": "core-verifier",
        "presentation_configuration_id": "proof-of-residence",
    },
    # Verifier CORE #2
    {
        "name": "European PID",
        "profile": "core",
        "description": "Request Person Identification Data with DCQL.",
        "verifier": "core-verifier",
        "presentation_configuration_id": "pid-sd-jwt",
    },
    # Verifier HAIP #1
    {
        "name": "Proof of residence",
        "profile": "haip",
        "description": "Request the fixed Proof of Residence SD-JWT claims.",
        "verifier": "haip-verifier-2",
        "presentation_configuration_id": "proof-of-residence",
    },
    # Verifier HAIP #2
    {
        "name": "European PID",
        "profile": "haip",
        "description": "Request Person Identification Data with DCQL.",
        "verifier": "haip-verifier-2",
        "presentation_configuration_id": "pid-sd-jwt",
    },
    # Verifier HAIP #3
    {
        "name": "Document signature",
        "profile": "haip",
        "description": "Approve a fictitious CSC signing transaction using the CORE-issued QES attestation; signed HAIP request and encrypted response.",
        "verifier": "haip-verifier-2",
        "presentation_configuration_id": "document-signature",
    },
    # Verifier CORE #3
    {
        "name": "Age verification",
        "profile": "core",
        "description": "Request age_over_18=true from the European Proof of Age mdoc.",
        "verifier": "age-verifier",
        "presentation_configuration_id": "age-verification",
    },
    # Verifier CORE #4
    {
        "name": "Driving licence (mDL)",
        "profile": "core",
        "description": "Verify an ISO mDL: identity, portrait and driving privileges.",
        "verifier": "core-verifier",
        "presentation_configuration_id": "driving-licence",
    },
    # Verifier CORE #5
    {
        "name": "Greek PID SD-JWT",
        "profile": "core",
        "description": "Verify the Greek PID identity claims with holder binding.",
        "verifier": "core-verifier",
        "presentation_configuration_id": "greek-pid-sd-jwt",
    },
    # Verifier HAIP #4
    {
        "name": "Driving licence (mDL)",
        "profile": "haip",
        "description": "Verify an ISO mDL with HAIP session and device binding.",
        "verifier": "haip-verifier-2",
        "presentation_configuration_id": "driving-licence",
    },
    # Verifier CORE #6
    {"name": "EU PID mdoc — Rulebook actuel", "profile": "core",
     "description": "Verify structured place_of_birth using the current EU PID encoding.",
     "verifier": "core-verifier", "presentation_configuration_id": "eu-pid-mdoc"},
    # Verifier HAIP #5
    {"name": "EU PID mdoc — Rulebook actuel", "profile": "haip",
     "description": "Verify structured place_of_birth using the current EU PID encoding.",
     "verifier": "haip-verifier-2", "presentation_configuration_id": "eu-pid-mdoc"},
    # Verifier HAIP #6 — both credentials are required in one session.
    {"name": "EU PID mdoc + driving licence (mDL)", "profile": "haip",
     "description": "Present both an EU PID mdoc and an ISO mDL; both documents are required.",
     "verifier": "haip-verifier-2", "presentation_configuration_id": "pid-mdoc-and-mdl"},
    # Verifier HAIP #7 — both SD-JWT credentials are required.
    {"name": "PID + proof of residence (SD-JWT)", "profile": "haip",
     "description": "Present both a PID and a proof of residence SD-JWT; both documents are required.",
     "verifier": "haip-verifier-2", "presentation_configuration_id": "pid-sd-jwt-and-proof-of-residence"},
    # Verifier DIIP V5 #1 — non-qualified employee EAA, no PID/QES claim.
    {"name": "Employee badge EAA", "profile": "diip_v5",
     "description": "Verify the fictitious employee badge SD-JWT with did:web Issuer and did:jwk holder binding. DIIP subset, not full conformance.",
     "verifier": "diip-employee-verifier", "presentation_configuration_id": "employee-sd-jwt"},
    # Verifier HAIP #8 — no selectively disclosable attributes requested.
    {"name": "PID mdoc — no attributes requested", "profile": "haip",
     "description": "Verify PID authenticity and holder binding without requesting identity attributes. Technical document metadata remains visible.",
     "verifier": "haip-pid-no-claims", "presentation_configuration_id": "pid-mdoc-no-claims"},
    # Verifier HAIP #9 — BCDiploma SD-JWT on the existing HAIP Verifier 2.
    {"name": "BCdiploma · Degree completion (SD-JWT)", "profile": "haip",
     "description": "Present the BCdiploma pilot SD-JWT degree: holder names, degree title, academic year and awarding institution. Fictitious test credentials have no legal value.",
     "verifier": "haip-verifier-2", "presentation_configuration_id": "bcdiploma-degree-sd-jwt"},
    # Verifier HAIP #10 — exact enrolment VCT, separate from the diploma query.
    {"name": "BCdiploma · Certificate of enrolment (SD-JWT)", "profile": "haip",
     "description": "Present the BCdiploma test enrolment attestation: holder names, programme, academic year and institution. Wallet holder binding is required. Fictitious enrolment; no degree or live enrolment verification.",
     "verifier": "haip-verifier-2", "presentation_configuration_id": "bcdiploma-enrollment-sd-jwt"},
    # Verifier HAIP #11 — the Hub constrains the signed kind, not the title.
    {"name": "Wallet Companion — Declaration on Honour", "profile": "haip",
     "description": (
         "Present a holder-bound personal declaration with the signed type statement. "
         "The full author object is disclosed. The sandbox identity and data are fictitious. "
         "Cryptographic verification cannot establish whether the statement is true."
     ),
     "verifier": "haip-verifier-3", "presentation_configuration_id": STATEMENT_CONFIGURATION},
    # Verifier HAIP #12 — same configuration as the Custom APIs PID guide.
    {"name": "PID mdoc — Digital Credentials API",
     "profile": "haip", "dc_default": True,
     "description": "Present a France Identité PID with the browser Wallet chooser. Use a test identity.",
     "verifier": "haip-verifier-2",
     "presentation_configuration_id": "france-identite-pid-mdoc"},
    {"name": "PID mdoc — ISO 18013-7 Annex C", "profile": "iso", "dc_default": True,
     "dc_api_protocol": "org-iso-mdoc",
     "description": "Use a signed ISO reader request. Only wallets supporting org-iso-mdoc can answer.",
     "verifier": "haip-verifier-2", "presentation_configuration_id": "france-identite-pid-mdoc"},
    {"name": "PID mdoc — Auto (two signed protocols)", "profile": "iso", "dc_default": True,
     "dc_api_protocol": "auto",
     "description": "Let the browser and wallet choose between signed OpenID4VP and ISO 18013-7 Annex C.",
     "verifier": "haip-verifier-2", "presentation_configuration_id": "france-identite-pid-mdoc"},
    # Maximum: twenty-three fixed use cases across all profiles.
)

VERIFIER_PROFILE_COLUMNS = (
    ("core", "Default (CORE)"),
    ("haip", "EUDIW light (HAIP)"),
    ("diip_v5", "DIIP v5"),
    ("iso", "ISO mdoc / DC API"),
)
VERIFIER_PROFILES = frozenset(profile for profile, _label in VERIFIER_PROFILE_COLUMNS)
MAX_VERIFIER_USE_CASES = 23


def _validated_use_cases(values) -> tuple[dict[str, str | int], ...]:
    if not values or len(values) > MAX_VERIFIER_USE_CASES:
        raise RuntimeError("Configure between one and twenty-three Verifier use cases")
    required = ("name", "verifier", "presentation_configuration_id")
    normalized = []
    numbers = {}
    seen = set()
    for position, raw in enumerate(values, 1):
        item = {name: str(raw.get(name, "")).strip() for name in required}
        missing = [name for name in required if not item[name]]
        if missing:
            raise RuntimeError(f"Use case #{position} is missing: {', '.join(missing)}")
        protocol = raw.get("dc_api_protocol")
        if protocol is not None:
            if protocol not in ("org-iso-mdoc", "auto") or raw.get("profile") != "iso":
                raise RuntimeError("Unknown signed mdoc protocol")
            item["dc_api_protocol"] = protocol
        identifier = (item["verifier"], item["presentation_configuration_id"], protocol)
        if identifier in seen:
            raise RuntimeError(f"Duplicate Verifier use case: {identifier!r}")
        seen.add(identifier)
        item["profile"] = str(raw.get("profile") or "core").strip().lower()
        if item["profile"] not in VERIFIER_PROFILES:
            supported = ", ".join(
                profile for profile, _label in VERIFIER_PROFILE_COLUMNS
            )
            raise RuntimeError(
                f"Verifier use case #{position} has unsupported profile "
                f"{item['profile']!r}; expected one of: {supported}"
            )
        if raw.get("dc_default"):
            item["dc_default"] = True
        item["description"] = str(raw.get("description", "")).strip()
        if raw.get("disabled_reason"):
            item["disabled_reason"] = str(raw["disabled_reason"]).strip()
        item["test_number"] = scenario_number(numbers, item["profile"], raw)
        # Reserve IDs 5–8 so stale EUDI forms cannot start a different presentation.
        item["id"] = str(position - 1 if position <= 5 else position + 3)
        normalized.append(item)
    return tuple(normalized)


USE_CASES = _validated_use_cases(USE_CASES)


MENU_HTML = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width,initial-scale=1">
  <title>openid4vc-hub Verifier Tests</title>
  <style>
    *, *::before, *::after { box-sizing: border-box; }
    html { overflow-x: hidden; }
    body { width: 100%; overflow-x: hidden; font-family: system-ui, sans-serif; max-width: 1180px; margin: 40px auto; padding: 0 20px; }
    .sandbox-nav { display: flex; align-items: center; justify-content: space-between; gap: 20px; margin-bottom: 34px; }
    .sandbox-brand { display: flex; align-items: center; gap: 10px; color: inherit; font-weight: 750; text-decoration: none; }
    .sandbox-logo { display: block; width: 40px; height: 40px; object-fit: contain; }
    .sandbox-links { display: flex; align-items: center; gap: 16px; }
    .sandbox-links a { color: #355363; font-weight: 650; text-decoration: none; }
    .sandbox-links a:hover { text-decoration: underline; }
    h1 { margin-bottom: 6px; overflow-wrap: anywhere; }
    .muted { color: #666; }
    .profile-tabs { display: flex; gap: 6px; max-width: 100%; margin-top: 26px; overflow-x: auto; border-bottom: 1px solid #ccc; }
    .profile-tab { flex: 0 0 auto; border: 1px solid transparent; border-bottom: 0; border-radius: 10px 10px 0 0; padding: 12px 18px; background: transparent; color: #555; font: inherit; font-weight: 700; cursor: pointer; }
    .profile-tab:hover { background: #f4f4f4; color: #111; }
    .profile-tab:focus-visible { outline: 3px solid #75a7d7; outline-offset: -3px; }
    .profile-tab.is-active { border-color: #ccc; background: #fafafa; color: #111; }
    .profile-count { display: inline-block; min-width: 20px; margin-left: 7px; border-radius: 999px; padding: 1px 6px; background: #e7e7e7; font-size: 12px; text-align: center; }
    .profile-panels, .profile-panel, .verifier-list { width: 100%; max-width: 100%; min-width: 0; }
    .profile-panel { border: 1px solid #ccc; border-top: 0; border-radius: 0 0 14px 14px; padding: 24px; background: #fafafa; }
    .profile-panel[hidden] { display: none; }
    .profile-heading { display: flex; align-items: baseline; justify-content: space-between; gap: 16px; min-width: 0; margin-bottom: 18px; }
    .profile-heading h2 { margin: 0; font-size: 23px; }
    .verifier-list { display: grid; gap: 14px; }
    .case { width: 100%; min-width: 0; border: 1px solid #ddd; border-radius: 12px; padding: 18px 20px; background: #fff; }
    .case:hover { border-color: #777; }
    .test-title { display: flex; align-items: center; gap: 10px; margin-bottom: 10px; }
    .case .test-title h3 { min-width: 0; margin: 0; font-size: 19px; }
    .test-number { flex: 0 0 auto; border-radius: 999px; padding: 3px 9px; background: #dceef7; color: #164e68; font-size: 13px; font-weight: 800; line-height: 1.4; }
    .case-metadata { display: grid; grid-template-columns: minmax(120px, auto) minmax(0, 1fr); gap: 6px 18px; }
    .case button { margin-top: 14px; padding: 10px 16px; font-size: 16px; cursor: pointer; }
    .empty { color: #777; margin: 0; }
    .error { background: #fff1f1; border: 1px solid #e5a5a5; padding: 12px; border-radius: 8px; white-space: pre-wrap; margin-top: 20px; }
    code { word-break: break-all; }
    @media (max-width: 700px) {
      body { margin-top: 24px; }
      .sandbox-nav { align-items: flex-start; flex-direction: column; }
      .profile-panel { padding: 16px; }
      .case-metadata { grid-template-columns: 1fr; gap: 2px; }
    }
  </style>
</head>
<body>
  <header class="sandbox-nav">
    <a class="sandbox-brand" href="{{ home_url }}"><img class="sandbox-logo" src="{{ url_for('static', filename='img/talao-icon.png') }}" alt=""><span>Web3 Digital Wallet</span></a>
    <nav class="sandbox-links" aria-label="Sandbox navigation"><a href="{{ home_url }}">← Home</a><a href="https://www.talao.io/" target="_blank" rel="noopener noreferrer">Talao ↗</a></nav>
  </header>
  <h1>{% if single_test %}Verifier test{% else %}Select a presentation use case{% endif %}</h1>
  {% if single_test %}<p><a href="{{ url_for('.index') }}">All Verifier tests</a></p>{% endif %}
  <p class="muted">Target: <strong>{{ target }}</strong> — Hub API: <code>{{ hub }}</code></p>
  {% if error %}<div class="error">{{ error }}</div>{% endif %}
  <div class="profile-tabs" role="tablist" aria-label="Verifier profiles">
    {% for column in verifier_columns %}
      <button class="profile-tab{% if loop.first %} is-active{% endif %}" id="verifier-tab-{{ column.profile }}" type="button" role="tab" aria-selected="{{ 'true' if loop.first else 'false' }}" aria-controls="verifier-panel-{{ column.profile }}" tabindex="{{ '0' if loop.first else '-1' }}" data-tab-target="verifier-panel-{{ column.profile }}">
        {{ column.label }}<span class="profile-count">{{ column.use_cases|length }}</span>
      </button>
    {% endfor %}
  </div>
  <div class="profile-panels">
    {% for column in verifier_columns %}
      <section class="profile-panel" id="verifier-panel-{{ column.profile }}" role="tabpanel" aria-labelledby="verifier-tab-{{ column.profile }}" data-profile="{{ column.profile }}"{% if not loop.first %} hidden{% endif %}>
        <div class="profile-heading"><h2>{{ column.label }}</h2><span class="muted">{{ column.use_cases|length }} use case{% if column.use_cases|length != 1 %}s{% endif %}</span></div>
        <div class="verifier-list">
          {% for use_case in column.use_cases %}
            <form class="case" method="post" action="{{ url_for('.start_presentation') }}">
              <input type="hidden" name="use_case" value="{{ use_case.id }}">
              <div class="test-title">
                <a class="test-number" href="{{ url_for('.test_detail', profile=column.profile, test_number=use_case.get("test_number", loop.index)) }}" data-test-number="{{ use_case.get("test_number", loop.index) }}" aria-label="Test number {{ use_case.get("test_number", loop.index) }}">#{{ use_case.get("test_number", loop.index) }}</a>
                <h3>{{ use_case.name }}</h3>
              </div>
              <p>{{ use_case.description }}</p>
              <div class="case-metadata">
                <span>Verifier:</span><code>{{ use_case.verifier }}</code>
                <span>Configuration:</span><code>{{ use_case.presentation_configuration_id }}</code>
              </div>
              {% if use_case.profile == "haip" and not use_case.dc_default %}<label><input type="checkbox" name="application_redirect" value="1"> Confirm Wallet return in this browser</label><p class="muted">Check for a same-browser Wallet return. Leave unchecked for a cross-device QR test using polling.</p>{% endif %}
              {% if smartphone %}<input type="hidden" name="open_wallet" value="1">{% endif %}
              {% if use_case.get("disabled_reason") %}
              <p class="muted" role="note">{{ use_case.disabled_reason }}</p>
              <button type="submit" disabled>Unavailable</button>
              {% else %}
              {% if use_case.profile in ["haip", "core", "iso"] and use_case.verifier != "age-verifier" %}
              <input type="hidden" name="dc_csrf" value="{{ dc_csrf }}">
              {% if use_case.dc_default %}<button type="submit" name="invocation" value="dc_api">Prepare PID with DC API</button>{% endif %}
              {% if not use_case.dc_default %}<button type="submit">{% if smartphone %}Open in Wallet{% else %}Generate QR Code{% endif %}</button>
              <button type="submit" name="invocation" value="dc_api">Use Digital Credentials API</button>{% endif %}
              {% else %}
              <button type="submit">{% if smartphone %}Open in Wallet{% else %}Generate QR Code{% endif %}</button>
              {% endif %}
              {% endif %}
            </form>
          {% else %}
            <p class="empty">No Verifier configured yet.</p>
          {% endfor %}
        </div>
      </section>
    {% endfor %}
  </div>
  <script>
    (() => {
      const currentUrl = new URL(window.location.href);
      if (currentUrl.searchParams.has('error')) {
        currentUrl.searchParams.delete('error');
        history.replaceState(
          null,
          '',
          currentUrl.pathname + currentUrl.search + currentUrl.hash,
        );
      }
      const tabs = Array.from(document.querySelectorAll('[role="tab"]'));
      const activate = (tab, updateHash = true) => {
        tabs.forEach((candidate) => {
          const active = candidate === tab;
          candidate.classList.toggle('is-active', active);
          candidate.setAttribute('aria-selected', active ? 'true' : 'false');
          candidate.tabIndex = active ? 0 : -1;
          document.getElementById(candidate.dataset.tabTarget).hidden = !active;
        });
        if (updateHash) history.replaceState(null, '', '#profile-' + tab.id.replace('verifier-tab-', ''));
      };
      tabs.forEach((tab, index) => {
        tab.addEventListener('click', () => activate(tab));
        tab.addEventListener('keydown', (event) => {
          let next = null;
          if (event.key === 'ArrowRight') next = tabs[(index + 1) % tabs.length];
          if (event.key === 'ArrowLeft') next = tabs[(index - 1 + tabs.length) % tabs.length];
          if (event.key === 'Home') next = tabs[0];
          if (event.key === 'End') next = tabs[tabs.length - 1];
          if (next) { event.preventDefault(); activate(next); next.focus(); }
        });
      });
      const requestedProfile = location.hash.replace('#profile-', '');
      const requestedTab = document.getElementById('verifier-tab-' + requestedProfile);
      if (requestedTab) activate(requestedTab, false);
    })();
  </script>
</body>
</html>
"""

STATEMENT_HTML = """
<section id="statement-summary" class="card" hidden aria-live="polite">
  <h2>Declaration on Honour</h2>
  <p>Cryptographic verification cannot establish whether the facts declared are true.</p>
  <dl style="overflow-wrap:anywhere"></dl>
</section>
<script src="{{ url_for('static', filename='js/companion-statement.js') }}"></script>
"""

PRESENTATION_HTML = """
<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>OIDC4VP Test</title>
<style>body{font-family:system-ui,sans-serif;max-width:920px;margin:30px auto;padding:0 20px}.sandbox-nav{display:flex;align-items:center;justify-content:space-between;gap:20px;margin-bottom:28px}.sandbox-brand{display:flex;align-items:center;gap:10px;color:inherit;font-weight:750;text-decoration:none}.sandbox-logo{display:block;width:40px;height:40px;object-fit:contain}.sandbox-links{display:flex;align-items:center;gap:16px}.sandbox-links a{color:#355363;font-weight:650;text-decoration:none}.sandbox-links a:hover{text-decoration:underline}.card{border:1px solid #ddd;border-radius:12px;padding:20px;margin:18px 0}.card[hidden]{display:none}.qr{text-align:center}.qr img{width:min(430px,90vw)}.wallet-button{display:inline-block;padding:15px 22px;border-radius:9px;background:#1769aa;color:#fff;font-size:18px;font-weight:700;text-decoration:none}.wallet-button:focus,.wallet-button:hover{background:#0f4f82}.status{font-size:24px;font-weight:700}.pending{color:#765b00}.warning{color:#765b00}.success{color:#08752d}.failure{color:#a31616}pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f6f6f6;padding:12px;border-radius:8px}code{word-break:break-all}details.protocol-json{margin-top:14px}.card details summary{cursor:pointer;font:700 16px/1.4 system-ui,sans-serif}@media(max-width:600px){.sandbox-nav{align-items:flex-start;flex-direction:column}}</style></head><body>
<header class="sandbox-nav"><a class="sandbox-brand" href="{{ home_url }}"><img class="sandbox-logo" src="{{ url_for('static', filename='img/talao-icon.png') }}" alt=""><span>Web3 Digital Wallet</span></a><nav class="sandbox-links" aria-label="Sandbox navigation"><a href="{{ home_url }}">← Home</a><a href="{{ url_for('.index') }}">Verifier tests</a></nav></header>
<h1>{{ use_case.name }}</h1><div class="card"><div id="status" class="status pending">Waiting for the Wallet…</div><p id="message">{% if digital %}Select your Wallet and approve the requested information.{% elif application_return %}Open the Wallet on this device and return in this browser to confirm the result.{% elif smartphone %}Open the request in your mobile wallet.{% else %}Scan the QR code with the mobile wallet.{% endif %}</p></div>
{% if digital %}<p id="dc-selected" role="status" hidden></p>{% endif %}
<div id="qr-card" class="card qr">{% if digital %}
<button type="button" class="wallet-button" id="dc-open">Choose a Wallet</button>
<p>Offered protocols: <code>{{ digital.requests|map(attribute='protocol')|join(' · ') }}</code></p>
<script type="application/json" id="dc-options">{{ digital|tojson }}</script>
{% elif smartphone %}<a id="wallet-deep-link" class="wallet-button" href="{{ qr_code_content }}">Open in Wallet</a>{% else %}<img src="{{ qr_image }}" alt="OIDC4VP Wallet invocation QR code">{% endif %}</div>
{% if digital %}
<form id="dc-fallback" method="post" action="{{ url_for('.start_presentation') }}">
  <input type="hidden" name="use_case" value="{{ use_case.id }}">
  <button type="submit" name="invocation" value="redirect">Start a new QR / Wallet link test</button>
</form>
<script src="{{ url_for('static', filename='js/dc-api.js') }}?v=0.1.9"></script>
{% endif %}
{% if statement %}""" + STATEMENT_HTML + """{% endif %}
<div class="card"><strong>Presentation ID</strong><pre>{{ presentation_id }}</pre><strong>Verifier</strong><pre>{{ use_case.verifier }}</pre><strong>Configuration</strong><pre>{{ use_case.presentation_configuration_id }}</pre>{% if not digital %}<details><summary>QR code content</summary><pre>{{ qr_code_content }}</pre></details>{% endif %}<details class="protocol-json"><summary>Authorization Request (JSON)</summary><pre id="authorization-request-json">{{ authorization_request_json }}</pre></details>{% if transaction_data_json %}<details class="protocol-json"><summary>Transaction data (decoded)</summary><pre id="transaction-data-json">{{ transaction_data_json }}</pre></details>{% endif %}</div>
<div class="card"><h2>Credential validation details — SD-JWT / mdoc</h2><pre id="mdoc-details">Waiting for a verified presentation.</pre><p>Certificate chain summaries when supplied, credential validity, algorithms, disclosed element counts and trust policy. SD-JWT timestamps are Unix seconds; a received chain summary does not establish path validation. Certificate revocation is not checked.</p></div>
<div class="card"><h2>Data received and verified</h2><section id="verification-portraits" hidden><h3>Disclosed portraits</h3><div id="portrait-images"></div><p id="portrait-message" role="status"></p></section><pre id="verified-data">Waiting for a valid presentation.</pre></div>
<script src="{{ url_for('static', filename='js/verifier-portraits.js') }}?v=20261213"></script>
<div class="card"><details open><summary>Complete polling response</summary><pre id="polling-response">Waiting for the first response.</pre></details><p><a href="{{ url_for('.index') }}">New test</a></p></div>
<script>{% if auto_open_wallet %}window.location.href = document.getElementById("wallet-deep-link").href;{% endif %}const statusUrl={{ status_url|tojson }};const portraitsUrl={{ portraits_url|tojson }};let stopped=false;async function poll(){if(stopped)return;try{const response=await fetch(statusUrl,{headers:{Accept:"application/json"}});const payload=await response.json();document.getElementById("polling-response").textContent=JSON.stringify(payload,null,2);const status=payload.status||"pending";const statusEl=document.getElementById("status");if(["response_received","completed","failed"].includes(status)){document.getElementById("qr-card").hidden=true}if(payload.continuation_status==="pending"){statusEl.textContent="Waiting for Wallet browser return";document.getElementById("message").textContent="Return in the original browser to confirm this presentation."}else if(payload.continuation_status==="expired"){stopped=true;statusEl.textContent="Wallet return expired"}else if(status==="completed"){stopped=true;
{% if statement %}
if (!response.ok || typeof showStatement !== "function" || !showStatement(payload, {{ presentation_id|tojson }})) {
  statusEl.className = "status failure";
  statusEl.textContent = "Declaration not accepted";
  document.getElementById("message").textContent =
    "The response does not meet the statement, holder binding or trust requirements. See the complete polling response.";
  return;
}
{% endif %}
statusEl.className="status success";statusEl.textContent="✓ Presentation verified";const warnings=Object.entries(payload.credentials||{}).flatMap(([query,items])=>items.flatMap(item=>(item.verification?.warnings||[]).map(w=>query+": "+w.message)));if(warnings.length){statusEl.className="status warning";statusEl.textContent="Presentation accepted with warning";document.getElementById("message").textContent=warnings.join("; ")}else{document.getElementById("message").textContent="All protocol and credential checks succeeded.";}document.getElementById("verified-data").textContent=JSON.stringify({credentials:payload.credentials,verification:payload.verification},null,2);showVerificationPortraits(portraitsUrl);const mdocs=Object.entries(payload.credentials||{}).flatMap(([query,items])=>items.map(item=>({query,format:item.format,vct:item.vct,doctype:item.doctype,issuer:item.issuer,verification:item.verification,sd_jwt:item.sd_jwt,mdoc:item.mdoc})));document.getElementById("mdoc-details").textContent=mdocs.length?JSON.stringify(mdocs,null,2):"No credential diagnostics in this presentation."}else if(status==="failed"||status==="expired"){stopped=true;statusEl.className="status failure";statusEl.textContent="✗ "+status;document.getElementById("message").textContent=(payload.error&&payload.error.description)||payload.error_description||"Presentation failed."}else{statusEl.textContent=status}}catch(error){document.getElementById("message").textContent="Status check failed: "+error}if(!stopped)setTimeout(poll,1500)}
{% if digital %}
setupDigitalPresentation({{ dc_url|tojson }}, {{ dc_csrf|tojson }}, {{ dc_token|tojson }}, {{ expires_at|tojson }}, poll);
{% else %}poll();{% endif %}</script></body></html>
"""


def verified_portraits(result):
    """Preview only successfully verified claims released by the Hub result gate."""
    if (not isinstance(result, dict) or result.get("status") != "completed"
            or result.get("continuation_status") in {"pending", "expired"}):
        return []
    _, _, portraits = present_identity_images(result.get("credentials", {}), {})
    return portraits


def create_verifier_blueprint(
    settings: SandboxSettings,
    use_cases: tuple[dict[str, str | int], ...] = USE_CASES,
    *,
    sandbox_home_endpoint: str | None = None,
) -> Blueprint:
    blueprint = Blueprint("verifier_test", __name__)

    @blueprint.record_once
    def configure_browser_session(state):
        # Stable across sandbox workers; domain separation from API authentication.
        if not state.app.secret_key:
            state.app.secret_key = hashlib.sha256(
                ("sandbox-browser-session:" + settings.api_key).encode()
            ).digest()
        state.app.config["SESSION_COOKIE_HTTPONLY"] = True
        state.app.config["SESSION_COOKIE_SAMESITE"] = "Lax"

    validated_use_cases = _validated_use_cases(use_cases)
    verifier_columns = []
    for profile, label in VERIFIER_PROFILE_COLUMNS:
        if profile == "ebsi_v4":
            continue
        profile_use_cases = []
        for use_case in validated_use_cases:
            if use_case["profile"] != profile:
                continue
            profile_use_cases.append(use_case)
        if profile == "iso" and not profile_use_cases:
            continue
        verifier_columns.append(
            {
                "profile": profile,
                "label": label,
                "use_cases": tuple(profile_use_cases),
            }
        )
    verifier_columns = tuple(verifier_columns)
    use_cases_by_id = {item["id"]: item for item in validated_use_cases}

    def sandbox_home_url() -> str:
        return url_for(sandbox_home_endpoint or ".index")

    def dc_csrf():
        return session.setdefault("dc_csrf", secrets.token_urlsafe(24))

    def dc_request_allowed(token):
        origin = settings.browser_origin
        return bool(
            settings.api_key and origin.startswith("https://")
            and request.headers.get("Origin") == origin
            and token and token.isascii()
            and secrets.compare_digest(session.get("dc_csrf", ""), token)
        )

    @blueprint.get("/")
    def index():
        return render_template_string(
            MENU_HTML,
            dc_csrf=dc_csrf(),
            target=settings.target,
            hub=settings.hub_api_base_url,
            verifier_columns=verifier_columns,
            home_url=sandbox_home_url(),
            error=request.args.get("error"),
            smartphone=is_smartphone_request(request.headers),
        )

    @blueprint.get("/<profile>/<int:test_number>")
    def test_detail(profile: str, test_number: int):
        column = next(
            (column for column in verifier_columns if column["profile"] == profile),
            None,
        )
        if column is None:
            abort(404)
        use_case = next((item for item in column["use_cases"]
                         if item["test_number"] == test_number), None)
        if use_case is None:
            abort(404)
        return render_template_string(
            MENU_HTML,
            dc_csrf=dc_csrf(),
            target=settings.target,
            hub=settings.hub_api_base_url,
            verifier_columns=({**column, "use_cases": (use_case,)},),
            home_url=sandbox_home_url(),
            error=None,
            single_test=True,
            smartphone=is_smartphone_request(request.headers),
        )

    @blueprint.post("/start")
    def start_presentation():
        use_case = use_cases_by_id.get(request.form.get("use_case", ""))
        if use_case is None:
            return redirect(url_for(".index", error="Select a configured use case."))
        if use_case.get("disabled_reason"):
            return redirect(url_for(".index", error=use_case["disabled_reason"]))
        payload = {
            "verifier": use_case["verifier"],
            "presentation_configuration_id": use_case["presentation_configuration_id"],
            "expires_in": settings.session_expires_in,
        }
        dc = request.form.get("invocation", "dc_api" if use_case.get("dc_default") else "redirect") == "dc_api"
        if dc:
            if not dc_request_allowed(request.form.get("dc_csrf")):
                return "DC API requires the configured HTTPS sandbox origin and original browser. Reload the test page.", 403
            if (use_case["profile"] not in ("haip", "core", "iso") or use_case["verifier"] == "age-verifier"
                    or request.form.get("application_redirect") == "1"):
                return "Use DC API without Wallet return confirmation on a signed Verifier.", 400
            payload.update(invocation="dc_api", origin=settings.browser_origin)
            if use_case.get("dc_api_protocol"):
                payload["dc_api_protocol"] = use_case["dc_api_protocol"]
        callback_id = None
        if (
            use_case["profile"] == "haip"
            and request.form.get("application_redirect") == "1"
        ):
            callback_id = secrets.token_urlsafe(24)
            payload["redirect_uri"] = url_for(
                ".wallet_callback",
                callback_id=callback_id,
                _external=True,
                _scheme="https"
                if request.is_secure
                or request.headers.get("X-Forwarded-Proto", "").split(",")[0].strip()
                == "https"
                else "http",
            )
        try:
            response = requests.post(
                hub_url(settings, "/api/v1/presentations"),
                headers=api_headers(settings),
                json=payload,
                timeout=settings.request_timeout,
            )
        except (requests.RequestException, RuntimeError) as error:
            return redirect(
                url_for(
                    ".index",
                    error=f"Cannot call openid4vc-hub API: {error}",
                )
            )
        body = response_json_or_text(response)
        if response.status_code not in {200, 201}:
            return redirect(
                url_for(
                    ".index",
                    error=json.dumps(body, indent=2, ensure_ascii=False),
                )
            )
        presentation_id = body.get("presentation_id")
        qr_content = body.get("qr_code_content")
        digital = body.get("digital") if dc else None
        if dc:
            try:
                mode = payload.get("dc_api_protocol", "openid4vp-v1-signed")
                expected = ["openid4vp-v1-signed", "org-iso-mdoc"] if mode == "auto" else [mode]
                entries = digital["requests"]
                if (body.get("invocation") != "dc_api" or not body["expires_at"] or not presentation_id
                        or [item["protocol"] for item in entries] != expected):
                    raise ValueError
                decoded = {}
                for item in entries:
                    data = item["data"]
                    if item["protocol"] == "org-iso-mdoc":
                        if set(data) != {"deviceRequest", "encryptionInfo"} or not all(
                            isinstance(value, str) and value for value in data.values()
                        ):
                            raise ValueError
                        decoded[item["protocol"]] = data
                    else:
                        decoded[item["protocol"]] = decode_compact_jwt_json(data["request"])
                preview = pretty_json(decoded[mode] if mode == "openid4vp-v1-signed" else decoded)
            except (TypeError, KeyError, ValueError, AttributeError, binascii.Error):
                return "The Hub did not return the requested signed protocols. Check Custom APIs 1.4.0 or 1.4.1 for ISO.", 502
        elif not presentation_id or not qr_content:
            return redirect(
                url_for(
                    ".index",
                    error=(
                        "Hub response is missing presentation_id or qr_code_content."
                    ),
                )
            )
        accessible = list(session.get("presentation_access", []))
        session["presentation_access"] = (accessible + [presentation_id])[-10:]
        if callback_id:
            pending = dict(session.get("presentation_returns", {}))
            pending[callback_id] = presentation_id
            session["presentation_returns"] = dict(list(pending.items())[-10:])
        dc_token = None
        if dc:
            dc_token = secrets.token_urlsafe(24)
            # Signed session cookie holds only opaque IDs and the local expiry.
            bound = dict(session.get("dc_pending", {}))
            bound[dc_token] = [presentation_id, time.time() + settings.session_expires_in]
            session["dc_pending"] = dict(list(bound.items())[-10:])
        authorization_request_json = preview if dc else _load_authorization_request_json(
            settings,
            qr_content,
        )
        smartphone = is_smartphone_request(request.headers)
        page = render_template_string(
            PRESENTATION_HTML,
            digital=digital,
            dc_token=dc_token,
            dc_csrf=session.get("dc_csrf"),
            dc_url=url_for(".dc_response"),
            expires_at=body.get("expires_at"),
            use_case=use_case,
            statement=use_case["presentation_configuration_id"] == STATEMENT_CONFIGURATION,
            presentation_id=presentation_id,
            qr_code_content=qr_content,
            qr_image=None if dc or smartphone else qr_data_uri(qr_content),
            smartphone=smartphone,
            auto_open_wallet=not dc and smartphone and request.form.get("open_wallet") == "1",
            home_url=sandbox_home_url(),
            status_url=url_for(".presentation_status", presentation_id=presentation_id),
            portraits_url=url_for(".presentation_portraits", presentation_id=presentation_id),
            authorization_request_json=authorization_request_json,
            transaction_data_json=_decoded_transaction_data_json(authorization_request_json),
            application_return=bool(callback_id),
        )

        return page, 200, {"Cache-Control": "no-store"}

    @blueprint.post("/dc-response")
    def dc_response():
        if not dc_request_allowed(request.headers.get("X-CSRF-Token")):
            return jsonify(error="forbidden"), 403
        token = request.headers.get("X-DC-Session", "")
        bound = session.get("dc_pending", {}).get(token)
        if not bound or bound[0] not in session.get("presentation_access", []):
            return jsonify(error="forbidden"), 403
        if bound[1] <= time.time():
            return jsonify(error="expired"), 410
        envelope = request.get_json(silent=True)
        if (not isinstance(envelope, dict) or set(envelope) not in ({"response"}, {"error"})
                or not isinstance(next(iter(envelope.values())), str)):
            return jsonify(error="invalid_response"), 400
        try:
            result = requests.post(
                hub_url(settings, f"/api/v1/presentations/{bound[0]}/response"),
                headers=api_headers(settings), json=envelope, timeout=settings.request_timeout,
                allow_redirects=False,
            )
        except (requests.RequestException, RuntimeError):
            return jsonify(error="hub_unavailable"), 502
        # The existing browser-bound GET renders the verified result and portraits.
        return jsonify(status="submitted"), result.status_code, {"Cache-Control": "no-store"}

    @blueprint.get("/status/<presentation_id>")
    def presentation_status(presentation_id: str):
        if presentation_id not in session.get("presentation_access", []):
            return jsonify(
                error="forbidden",
                error_description="The original browser session is required.",
            ), 403
        try:
            response = requests.get(
                hub_url(settings, f"/api/v1/presentations/{presentation_id}"),
                headers=api_headers(settings),
                timeout=settings.request_timeout,
            )
        except (requests.RequestException, RuntimeError) as error:
            return jsonify(error="hub_unavailable", error_description=str(error)), 502
        result = jsonify(response_json_or_text(response))
        result.headers["Cache-Control"] = "no-store"
        return result, response.status_code

    @blueprint.get("/portraits/<presentation_id>")
    def presentation_portraits(presentation_id: str):
        # Reuse the status route's browser ownership and Hub result access checks.
        response, status = presentation_status(presentation_id)
        if status != 200:
            response.headers["Cache-Control"] = "no-store"
            return response, status
        result = jsonify(portraits=verified_portraits(response.get_json()))
        result.headers["Cache-Control"] = "no-store"
        return result

    @blueprint.get("/callback/<callback_id>")
    def wallet_callback(callback_id: str):
        pending = dict(session.get("presentation_returns", {}))
        presentation_id = pending.get(callback_id)
        code = request.args.get("response_code", "")
        if not presentation_id or not code:
            return "The original browser session and response_code are required.", 400
        try:
            response = requests.post(
                hub_url(settings, f"/api/v1/presentations/{presentation_id}/confirm"),
                headers=api_headers(settings),
                json={"response_code": code},
                timeout=settings.request_timeout,
            )
        except (requests.RequestException, RuntimeError):
            return "Hub confirmation unavailable.", 502
        if response.status_code == 200:
            pending.pop(callback_id, None)
            session["presentation_returns"] = pending
        body = response_json_or_text(response)
        html = render_template_string(
            '<h1>Wallet return confirmation</h1>'
            '{% if statement %}' + STATEMENT_HTML + '''
            <p id="statement-error" hidden>Declaration not accepted. See the Hub response below.</p>
            <script>
              if (typeof showStatement !== "function" || !showStatement({{ statement|tojson }}, {{ presentation_id|tojson }})) {
                document.getElementById("statement-error").hidden = false;
              }
            </script>{% endif %}'''
            '<pre>{{ result }}</pre>'
            '{% for portrait in portraits %}<figure><img src="{{ portrait.src }}" '
            'alt="Verified disclosed portrait" style="max-width:240px;max-height:320px" '
            'width="{{ portrait.width }}" height="{{ portrait.height }}">'
            '<figcaption>{{ portrait.claim }} · Format: {{ portrait.format }} ({{ portrait.mime }})'
            ' · Dimensions: {{ portrait.width }} × {{ portrait.height }} pixels'
            ' · Original image size: {{ portrait.bytes }} bytes'
            '{% if portrait.converted %} · Browser preview converted to PNG.{% endif %}'
            '</figcaption></figure>{% endfor %}<a href="{{ home }}">Home</a>',
            result=pretty_json(body),
            presentation_id=presentation_id,
            statement=body if (
                response.status_code == 200 and body.get("status") == "completed"
                and body.get("presentation_configuration_id") == STATEMENT_CONFIGURATION
            ) else None,
            portraits=verified_portraits(body) if response.status_code == 200 else [],
            home=sandbox_home_url(),
        )
        return (
            html,
            response.status_code,
            {"Cache-Control": "no-store", "Referrer-Policy": "no-referrer"},
        )

    @blueprint.get("/health")
    def health():
        return jsonify(
            status="ok",
            target=settings.target,
            hub_api=settings.hub_api_base_url,
            use_cases=len(validated_use_cases),
        )

    return blueprint


def _decoded_transaction_data_json(authorization_request_json: str) -> str | None:
    """Display decoded objects without changing the original request or its hashes."""
    try:
        document = json.loads(authorization_request_json)
        if not isinstance(document, dict):
            return None
        payload = document.get("payload", document)
        if not isinstance(payload, dict) or "transaction_data" not in payload:
            return None
        values = payload["transaction_data"]
        if not isinstance(values, list):
            raise TypeError("transaction_data must be an array")
        decoded = []
        for value in values:
            if not isinstance(value, str):
                raise TypeError("transaction_data entries must be encoded strings")
            raw = base64.b64decode(
                value + "=" * (-len(value) % 4), altchars=b"-_", validate=True
            )
            transaction = json.loads(raw.decode("utf-8"))
            if not isinstance(transaction, dict):
                raise TypeError("Decoded transaction_data must contain JSON objects")
            decoded.append(transaction)
        return pretty_json(decoded) if decoded else None
    except (TypeError, ValueError, UnicodeError, binascii.Error) as error:
        return pretty_json({"error": "Transaction data preview unavailable", "description": str(error)})


def _load_authorization_request_json(
    settings: SandboxSettings,
    wallet_invocation_uri: str,
) -> str:
    try:
        parameters = parse_qs(urlsplit(wallet_invocation_uri).query)
        request_uri = parameters.get("request_uri", [""])[0]
        request_uri_method = parameters.get("request_uri_method", ["get"])[0]
        if not request_uri:
            document = {key: values[0] for key, values in parameters.items()}
            for key in ("dcql_query", "client_metadata", "verifier_info", "transaction_data"):
                if key in document:
                    document[key] = json.loads(document[key])
            return pretty_json(document)
        if request_uri_method.lower() == "post":
            compact = fetch_public_text_post(
                settings,
                request_uri,
                accept="application/oauth-authz-req+jwt",
                via_configured_hub=True,
            )
        elif request_uri_method.lower() == "get":
            compact = fetch_public_text(
                settings,
                request_uri,
                accept="application/oauth-authz-req+jwt",
                via_configured_hub=True,
            )
        else:
            raise ValueError(
                "Authorization Request preview does not support "
                f"request_uri_method={request_uri_method}"
            )
        return pretty_json(decode_compact_jwt_json(compact))
    except (requests.RequestException, RuntimeError, TypeError, ValueError) as error:
        return pretty_json(
            {"error": "Authorization Request unavailable", "description": str(error)}
        )


def create_verifier_app(
    settings: SandboxSettings | None = None,
    use_cases: tuple[dict[str, str | int], ...] = USE_CASES,
) -> Flask:
    settings = settings or SandboxSettings.from_environment()
    application = Flask(__name__, static_folder="sandbox_data/static")
    application.register_blueprint(create_verifier_blueprint(settings, use_cases))
    return application


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the Verifier test client")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", default=5056, type=int)
    parser.add_argument("--debug", action="store_true")
    arguments = parser.parse_args()
    settings = SandboxSettings.from_environment()
    if not settings.api_key:
        raise SystemExit(
            f"api_keys.{settings.target} is required in {settings.secrets_path.name}"
        )
    create_verifier_app(settings).run(
        host=arguments.host,
        port=arguments.port,
        debug=arguments.debug,
    )


if __name__ == "__main__":
    main()
