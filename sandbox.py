"""Unified Issuer and Verifier test sandbox for openid4vc-hub."""

from __future__ import annotations

import argparse
from pathlib import Path
from urllib.parse import urlsplit

from flask import Flask, jsonify, render_template_string, send_from_directory, url_for

from sandbox_common import SandboxSettings
from test_bridge_app import create_bridge_blueprint
from test_issuer_app import (
    ISSUER_PROFILE_COLUMNS,
    ISSUERS,
    create_issuer_blueprint,
)
from test_verifier_app import (
    USE_CASES,
    VERIFIER_PROFILE_COLUMNS,
    create_verifier_blueprint,
)

MENU_HTML = """
<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>Web3 Digital Wallet · OpenID4VC Sandbox</title>
  <style>
    *, *::before, *::after { box-sizing: border-box; }
    :root { color-scheme: light; overflow-x: hidden; }
    body { max-width: 100%; margin: 0; overflow-x: hidden; background: #f1f6f8; color: #132430; font-family: Inter, ui-sans-serif, system-ui, sans-serif; }
    .topbar { border-bottom: 1px solid #d7e2e7; background: rgba(255, 255, 255, .92); }
    .topbar-inner { display: flex; align-items: center; justify-content: space-between; gap: 24px; width: 100%; max-width: 1180px; margin: 0 auto; padding: 18px 20px; }
    .brand { display: flex; align-items: center; gap: 12px; color: inherit; text-decoration: none; }
    .brand-logo { display: block; width: 44px; height: 44px; object-fit: contain; }
    .brand-name { display: block; font-weight: 750; }
    .brand-product { display: block; margin-top: 2px; color: #647986; font-size: 14px; }
    .top-actions { display: flex; align-items: center; gap: 12px; }
    .company-link { color: #355363; font-weight: 650; text-decoration: none; }
    .company-link:hover { text-decoration: underline; }
    .environment { display: flex; align-items: center; gap: 9px; min-height: 40px; border: 1px solid #d5e1e7; border-radius: 999px; padding: 8px 13px; background: #f8fbfc; color: #48616f; }
    .environment-dot { width: 9px; height: 9px; border-radius: 50%; background: #0e9f79; box-shadow: 0 0 0 4px rgba(14, 159, 121, .12); }
    main { width: 100%; max-width: 1180px; margin: 0 auto; padding: 64px 20px 42px; }
    .eyebrow { margin: 0 0 12px; color: #087e76; font-size: 13px; font-weight: 750; letter-spacing: .09em; text-transform: uppercase; }
    h1 { max-width: 760px; margin: 0; overflow-wrap: anywhere; font-size: clamp(36px, 5vw, 62px); line-height: 1.04; letter-spacing: -.045em; }
    h1 span { color: #527887; }
    .lead { max-width: 680px; margin: 20px 0 0; overflow-wrap: anywhere; color: #586f7c; font-size: 18px; line-height: 1.6; }
    .choices { display: grid; grid-template-columns: repeat(2, minmax(0, 1fr)); gap: 20px; min-width: 0; margin-top: 38px; }
    .choice { position: relative; display: flex; min-width: 0; max-width: 100%; min-height: 310px; flex-direction: column; overflow: hidden; border: 1px solid #d4e0e6; border-radius: 20px; padding: 28px; background: #fff; color: inherit; text-decoration: none; box-shadow: 0 18px 50px rgba(27, 62, 80, .08); transition: transform .16s ease, border-color .16s ease, box-shadow .16s ease; }
    .choice::before { position: absolute; inset: 0 auto 0 0; width: 5px; background: #149c94; content: ""; }
    .choice.verifier::before { background: #5a70ca; }
    .choice.reader::before { background: #b77720; }
    .choice.bridge::before { background: #7b4ab0; }
    .bridge .choice-icon { background: #f3ebff; color: #6a3c9c; }
    .reader .choice-icon { background: #fff3df; color: #925d17; }
    .choice:hover { transform: translateY(-2px); border-color: #97adb8; box-shadow: 0 22px 58px rgba(27, 62, 80, .12); }
    .choice-top { display: flex; align-items: flex-start; justify-content: space-between; gap: 16px; }
    .choice-icon { display: grid; place-items: center; width: 46px; height: 46px; border-radius: 14px; background: #e4f6f3; color: #087e76; font-size: 22px; font-weight: 800; }
    .verifier .choice-icon { background: #edf0ff; color: #425bb8; }
    .count { color: #687e8a; font-size: 14px; }
    .choice h2 { margin: 26px 0 10px; font-size: 26px; }
    .choice p { margin: 0; color: #5b7180; line-height: 1.55; }
    .profiles { display: flex; flex-wrap: wrap; gap: 8px; margin: 22px 0 26px; }
    .profiles span { border-radius: 999px; padding: 5px 9px; background: #edf3f6; color: #415d6c; font-size: 13px; }
    .choice-action { display: flex; align-items: center; justify-content: space-between; gap: 14px; margin-top: auto; color: #132430; font-weight: 750; }
    .choice-action span:last-child { font-size: 20px; transition: transform .16s ease; }
    .choice:hover .choice-action span:last-child { transform: translateX(4px); }
    .guide { display: grid; grid-template-columns: auto repeat(3, minmax(0, 1fr)); align-items: center; gap: 22px; margin-top: 28px; border-top: 1px solid #d6e1e6; padding: 24px 4px 0; }
    .guide h2 { margin: 0; font-size: 18px; white-space: nowrap; }
    .step { display: flex; align-items: center; gap: 10px; color: #596f7b; }
    .step-number { display: grid; flex: 0 0 auto; place-items: center; width: 29px; height: 29px; border: 1px solid #c5d4dc; border-radius: 50%; color: #263e4c; font-weight: 700; }
    footer { display: flex; justify-content: space-between; gap: 20px; width: 100%; max-width: 1180px; margin: 0 auto; border-top: 1px solid #d6e1e6; padding: 22px 20px 28px; color: #6a7e89; font-size: 14px; }
    footer a { color: inherit; }
    code { overflow-wrap: anywhere; }
    @media (max-width: 760px) {
      .topbar-inner, .top-actions, footer { align-items: flex-start; flex-direction: column; }
      .top-actions { width: 100%; }
      .environment { max-width: 100%; white-space: normal; }
      main { padding-top: 42px; }
      .choices, .guide { grid-template-columns: minmax(0, 1fr); }
      .choice { min-height: 0; }
      .guide h2 { white-space: normal; }
    }
    @media (prefers-reduced-motion: reduce) {
      .choice, .choice-action span:last-child { transition: none; }
    }
  </style>
</head>
<body>
  <header class="topbar">
    <div class="topbar-inner">
      <a class="brand" href="{{ url_for('index') }}" aria-label="Web3 Digital Wallet Sandbox home">
        <img class="brand-logo" src="{{ url_for('static', filename='img/talao-icon.png') }}" alt="">
        <span><span class="brand-name">Web3 Digital Wallet</span><span class="brand-product">OpenID4VC Hub Sandbox</span></span>
      </a>
      <div class="top-actions">
        <a class="company-link" href="https://www.talao.io/" target="_blank" rel="noopener noreferrer">Talao ↗</a>
        <div class="environment" aria-label="Current Sandbox environment">
          <span class="environment-dot" aria-hidden="true"></span>
          <span><strong>{{ target }}</strong> · <code>{{ hub_api_base_url }}</code></span>
        </div>
      </div>
    </div>
  </header>
  <main>
    <section>
      <p class="eyebrow">Credential interoperability workspace</p>
      <h1>Test digital credentials, <span>from issuance to presentation.</span></h1>
      <p class="lead">Choose the journey you want to exercise. Each area lets you select a protocol profile and launch a complete Wallet test.</p>
    </section>
    <div class="choices">
      <a class="choice issuer" href="{{ url_for('issuer_test.index') }}">
        <div class="choice-top"><span class="choice-icon" aria-hidden="true">I</span><span class="count">{{ issuer_count }} scenarios</span></div>
        <h2>Issuer tests</h2>
        <p>Create a Credential Offer and validate end-to-end OID4VCI issuance journeys with a Wallet.</p>
        <div class="profiles" aria-label="Issuer profiles">{% for label in issuer_profiles %}<span>{{ label }}</span>{% endfor %}</div>
        <div class="choice-action"><span>Explore issuer tests</span><span aria-hidden="true">→</span></div>
      </a>
      <a class="choice verifier" href="{{ url_for('verifier_test.index') }}">
        <div class="choice-top"><span class="choice-icon" aria-hidden="true">V</span><span class="count">{{ verifier_count }} use cases</span></div>
        <h2>Verifier tests</h2>
        <p>Create an Authorization Request and inspect normalized claims after credential verification.</p>
        <div class="profiles" aria-label="Verifier profiles">{% for label in verifier_profiles %}<span>{{ label }}</span>{% endfor %}</div>
        <div class="choice-action"><span>Explore verifier tests</span><span aria-hidden="true">→</span></div>
      </a>
      <a class="choice reader" href="{{ url_for('reader_index') }}">
        <div class="choice-top"><span class="choice-icon" aria-hidden="true">R</span><span class="count">Proximity exchange</span></div>
        <h2>Reader requests</h2>
        <p>Scan a Wallet engagement QR code, request mdoc credentials over Bluetooth and inspect the response.</p>
        <div class="profiles" aria-label="Reader transport"><span>ISO 18013-5</span><span>QR + BLE</span><span>Chrome / Edge</span></div>
        <div class="choice-action"><span>Explore reader requests</span><span aria-hidden="true">→</span></div>
      </a>
      <a class="choice bridge" href="{{ url_for('bridge_test.index', entry='sandbox') }}">
        <div class="choice-top"><span class="choice-icon" aria-hidden="true">B</span><span class="count">Application login</span></div>
        <h2>OIDC Bridge tests</h2>
        <p>Explore five independent applications: identity, pseudonymous authentication, identity with verified email, age verification and a branded age experience.</p>
        <div class="profiles" aria-label="Bridge protocols"><span>OpenID Connect</span><span>Discovery</span><span>PKCE S256</span></div>
        <div class="choice-action"><span>Explore OIDC Bridge tests</span><span aria-hidden="true">→</span></div>
      </a>
    </div>
    <section class="guide" aria-label="Test journey">
      <h2>Three quick steps</h2>
      <div class="step"><span class="step-number">1</span><span>Choose a test area</span></div>
      <div class="step"><span class="step-number">2</span><span>Select a profile and scenario</span></div>
      <div class="step"><span class="step-number">3</span><span>Scan the QR code with the Wallet</span></div>
    </section>
  </main>
  <footer>
    <span>© Web3 Digital Wallet · <a href="https://www.talao.io/" target="_blank" rel="noopener noreferrer">talao.io</a></span>
    <span>Sandbox environment · For interoperability testing</span>
  </footer>
</body>
</html>
"""


def create_sandbox_app(settings: SandboxSettings | None = None) -> Flask:
    settings = settings or SandboxSettings.from_environment()
    application = Flask(__name__, static_folder="sandbox_data/static")
    application.config["SANDBOX_SETTINGS"] = settings
    application.register_blueprint(create_bridge_blueprint(settings), url_prefix="/bridge")
    application.register_blueprint(create_bridge_blueprint(settings, email_application=True), url_prefix="/bridge-email")
    for scenario, prefix in [('age', '/bridge-age'), ('age_branded', '/bridge-age-branded'), ('pseudonymous', '/bridge-pseudonymous')]:
        application.register_blueprint(create_bridge_blueprint(settings, scenario=scenario), url_prefix=prefix)
    application.register_blueprint(
        create_issuer_blueprint(settings, sandbox_home_endpoint="index"),
        url_prefix="/issuer",
    )
    application.register_blueprint(
        create_verifier_blueprint(settings, sandbox_home_endpoint="index"),
        url_prefix="/verifier",
    )

    reader_directory = Path(__file__).resolve().parent / "tools" / "mdoc-web-verifier"

    @application.get("/reader/")
    def reader_index():
        response = send_from_directory(reader_directory, "index.html")
        response.headers["Cache-Control"] = "no-store"
        return response

    @application.get("/reader/<path:filename>")
    def reader_asset(filename):
        response = send_from_directory(reader_directory, filename)
        response.headers["Cache-Control"] = "no-store"
        return response

    @application.get("/")
    def index():
        return render_template_string(
            MENU_HTML,
            target=settings.target,
            hub_api_base_url=settings.hub_api_base_url,
            issuer_count=sum(i["profile"] not in {"diip_v5", "ebsi_v4"} for i in ISSUERS),
            verifier_count=sum(i["profile"] not in {"diip_v5", "ebsi_v4"} for i in USE_CASES),
            issuer_profiles=[label for profile, label in ISSUER_PROFILE_COLUMNS if profile not in {"diip_v5", "ebsi_v4"}],
            verifier_profiles=[
                label for profile, label in VERIFIER_PROFILE_COLUMNS if profile not in {"diip_v5", "ebsi_v4"}
            ],
        )

    @application.get("/health")
    def health():
        return jsonify(
            status="ok",
            target=settings.target,
            hub_api_base_url=settings.hub_api_base_url,
            issuer_tests=url_for("issuer_test.health"),
            verifier_tests=url_for("verifier_test.health"),
        )

    return application


def main() -> None:
    parser = argparse.ArgumentParser(description="Run the openid4vc-hub sandbox")
    parser.add_argument("--host", default="127.0.0.1")
    parser.add_argument("--port", type=int, help="Default: 5077 for local bridge demos, otherwise 5055")
    parser.add_argument("--debug", action="store_true")
    parser.add_argument("--reload", action="store_true", help="Reload local source changes without enabling the debugger")
    arguments = parser.parse_args()
    settings = app.config["SANDBOX_SETTINGS"]
    if not settings.api_key:
        raise SystemExit(
            f"api_keys.{settings.target} is required in {settings.secrets_path.name}"
        )
    import json
    demos = json.loads(settings.secrets_path.read_text()).get('oidc_bridge_demos', {}).get(settings.target, {})
    local_demos = settings.target == 'local' and bool(demos)
    port = arguments.port if arguments.port is not None else (5077 if local_demos else 5055)
    callbacks = {urlsplit(value['redirect_uri']).port for value in demos.values()} if local_demos else set()
    if local_demos and port not in callbacks:
        parser.error('The local demo callbacks are registered on port 5077. Use that port or explicitly recreate demo callbacks.')
    print('Sandbox: http://' + arguments.host + ':' + str(port) + '/bridge/')
    import logging
    logging.getLogger("werkzeug").disabled = True  # Callback query strings contain one-time OIDC codes.
    app.run(
        use_reloader=arguments.reload or arguments.debug or local_demos,
        reloader_type="stat",
        host=arguments.host,
        port=port,
        debug=arguments.debug,
    )


app = create_sandbox_app()


if __name__ == "__main__":
    main()
