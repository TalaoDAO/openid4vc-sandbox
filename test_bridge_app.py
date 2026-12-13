"""External OIDC relying party for the sandbox. No Hub or bridge runtime imports."""

import base64
import binascii
from io import BytesIO
import hashlib
import hmac
import json
import os
import ipaddress
from pathlib import Path
import secrets
import sqlite3
import time
from contextlib import contextmanager
from urllib.parse import urlencode, urlsplit, urlunsplit

from flask import Blueprint, abort, current_app, g, jsonify, make_response, redirect, render_template_string, request, send_from_directory
from itsdangerous import BadSignature, URLSafeTimedSerializer
import requests
from PIL import Image, UnidentifiedImageError

SCENARIOS = {
    'pid': dict(path='/bridge', key='oidc_bridge', title='Identity verification', description='Sign in and share the authorized attributes from your current PID presentation.',
                passkey_note='If enabled: PID + a new passkey at sign-up, then your passkey on return visits. A fresh PID may still be required. Passkey-only sign-in returns your identifier, without identity attributes.', scope='openid profile'),
    'pseudonymous': dict(path='/bridge-pseudonymous', key='oidc_bridge_pseudonymous', title='Pseudonymous authentication', description='Sign in with a stable subject only. Check that ID Token and UserInfo contain no identity attributes.', scope='openid'),
    'pid_email': dict(path='/bridge-email', key='oidc_bridge_email', title='Identity + verified email', description='Present your PID, then verify a separate contact email by code when needed.',
                      passkey_note='If enabled: create a passkey at sign-up and use it on return visits. A fresh PID is required every time, plus an email code when needed.', scope='openid profile email'),
    'age': dict(path='/bridge-age', key='oidc_bridge_age', title='Age verification — 18+', description='Prove you are 18 or over without sharing your name or date of birth. No identity account is created.',
                passkey_note='No passkey is created or used. Present a fresh proof of age from your Wallet for each verification.', scope='openid age_verification'),
    'age_branded': dict(path='/bridge-age-branded', key='oidc_bridge_age_branded', title='Branded age verification', description='Northstar Events: a fictional company demonstrating a custom name, logo and colour, with redirect or popup.',
                        passkey_note='No passkey. Present a fresh Wallet proof of age, with the same checks in this window or a popup.', scope='openid age_verification'),
}
CONNECTORS_HOME = {'local': 'http://192.168.0.65:5093/', 'aws': 'https://wallet-connectors.com/'}
NAVIGATION = """<nav aria-label="Demo navigation">
{% if navigation_entry == 'connectors' %}<a href="{{ connectors_home }}">← Back to Wallet Connectors</a>{% else %}<a href="/">← Back to sandbox</a>{% endif %}
{% if scenario_id != 'pid' or result or error %}<a href="{{ demo_link('/bridge/') }}">All Wallet demos</a>{% endif %}
</nav>"""
PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width,initial-scale=1"><title>{{ scenario.title }} · Wallet demos</title>
<link rel="stylesheet" href="{{ base_path }}/assets/bridge-demos.css?v=20261213">
<script src="{{ base_path }}/assets/bridge-demos.js?v=20261123" defer></script>
</head><body><main>""" + NAVIGATION + """
{% if scenario_id == 'pid' and not result and not error %}<header><p class="eyebrow">EUDI Wallet Connect</p><h1>Wallet connection demos</h1><p>Choose an example and launch it. You will continue on the secure sign-in page.</p></header>
<div class="demo-grid">{% for key, demo in scenarios.items() if key != 'pseudonymous' %}
<article class="demo-card"{% if key == 'pid' %} id="login"{% endif %}>
<span class="number">0{{ loop.index }}</span><h2>{{ demo.title }}</h2><p>{{ demo.description }}</p><p class="passkey-note">{{ demo.passkey_note }}</p>
{% if launch_tokens.get(key) %}
<form method="post" action="{{ demo.path }}/start" data-wallet-demo="{{ demo.path }}">
<input type="hidden" name="csrf" value="{{ launch_tokens[key] }}"><input type="hidden" name="entry" value="{{ navigation_entry }}">
<input type="hidden" name="mode" value="redirect"><input type="hidden" name="flow" value="">
<button aria-label="Launch example: {{ demo.title }}">Launch example →</button>
{% if key == 'age_branded' %}<button type="button" class="secondary" data-popup>Open in a popup</button>{% endif %}
</form><p role="status" data-popup-status></p>
{% else %}<p>Client setup required</p>{% if key == 'pid' %}<p>Configure {{ config_key }}.{{ target }} in sandbox-secrets.json and register its exact callback. Use the documented client creation script.</p>{% else %}<a class="button" href="{{ demo_link(demo.path + '/') }}">View setup</a>{% endif %}{% endif %}
</article>{% endfor %}</div>
{% else %}
<section id="login" class="panel{% if branded %} branded{% endif %}">
{% if branded %}<img class="company-logo" src="{{ base_path }}/assets/northstar-events.png" alt="Northstar Events"><p class="eyebrow">Fictional company · Demonstration</p>{% endif %}
<h1>{{ scenario.title }}</h1><p>{{ scenario.description }}</p>
{% if scenario.passkey_note %}<p>{{ scenario.passkey_note }}</p>{% endif %}
{% if not configured %}<h2>Client setup required</h2><p>Configure {{ config_key }}.{{ target }} in sandbox-secrets.json and register its exact callback. Use the documented client creation script.</p>
{% elif error %}<h2>{{ 'Verification cancelled' if error == 'Verification cancelled. You can start again.' else 'Login unsuccessful' }}</h2><p>{{ error }}</p><a class="button" href="{{ demo_link(base_path + '/') }}">Start again</a>
{% elif result %}<h2>{{ 'Age eligibility confirmed' if age_application else 'OIDC authentication validated' }}</h2>
{% if age_application %}<p class="success">You are 18 or over. No name, birth date or email was requested.</p>{% elif pseudonymous_application %}<p class="success">Pseudonymous authentication validated: ID Token and UserInfo contain the same subject and no user attributes.</p><p>The bridge still verifies the PID; this is not anonymous authentication to the bridge.</p>{% else %}<p class="success">Identity verified{% if email_application %} with a separately verified contact email{% endif %}.</p>
{% for key, value in result.info|items %}{% if key != 'sub' %}<p><strong>{{ key }}</strong>: {% if value is mapping or (value is sequence and value is not string) %}<code>{{ value|tojson }}</code>{% else %}{{ value }}{% endif %}</p>{% endif %}{% endfor %}{% endif %}
{% for portrait in result.portraits|default([]) %}
<figure class="identity-portrait"><img src="{{ portrait.src }}" alt="Portrait received in {{ portrait.claim }}" width="{{ portrait.width }}" height="{{ portrait.height }}">
<figcaption><strong>{{ portrait.claim }}</strong><br>Format: {{ portrait.format }} ({{ portrait.mime }})<br>Dimensions: {{ portrait.width }} × {{ portrait.height }} pixels<br>Original image size: {{ portrait.bytes }} bytes{% if portrait.converted %}<br>Browser preview converted to PNG.{% endif %}</figcaption></figure>
{% endfor %}
{% if result.sub %}<p><strong>Subject (sub)</strong>: <code>{{ result.sub }}</code></p>{% endif %}
<details><summary>Technical details</summary><p>Signature, issuer, audience, expiry, nonce, PKCE exchange and UserInfo subject were checked. Raw access tokens, ID Tokens and client secrets are not displayed or persisted.</p>
<h3>Claims received (protocol values hidden)</h3><pre>{{ result.claims }}</pre><h3>UserInfo</h3><pre>{{ result.userinfo }}</pre></details>
<a class="button" href="{{ demo_link(base_path + '/') }}">New login</a>
{% else %}<form method="post" action="{{ base_path }}/start" data-wallet-demo="{{ base_path }}"><input type="hidden" name="csrf" value="{{ csrf }}">
{% if navigation_entry %}<input type="hidden" name="entry" value="{{ navigation_entry }}">{% endif %}
<input type="hidden" name="mode" value="redirect"><input type="hidden" name="flow" value="">
<button>{{ 'Login with EUDI Wallet + verified email' if email_application else 'Verify my age' if age_application else 'Login with EUDI Wallet' }}</button>
{% if branded %}<button type="button" data-popup>Open in a popup</button>{% endif %}</form><p role="status" data-popup-status></p>
<details><summary>Connection details</summary><p>Provider: <code>{{ issuer }}</code></p><p>Callback: <code>{{ callback_uri }}</code></p><p>Scopes: <code>{{ scenario.scope }}</code></p><p>No Hub API key is used by this OIDC client.</p></details>{% endif %}
{% if trace_id %}<p><a href="{{ base_path }}/trace/{{ trace_id }}">Download diagnostic trace</a></p>{% endif %}
</section>{% endif %}</main></body></html>"""
POPUP_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Wallet verification complete</title><script src="{{ base_path }}/assets/bridge-demos.js" defer></script></head><body>""" + NAVIGATION + """
<p>Verification finished. Return to the application to view the validated result.</p><div data-wallet-complete data-flow="{{ flow }}" data-result="{{ result_id }}"></div>
<a href="{{ base_path }}/result/{{ result_id }}">View result here</a></body></html>"""


def present_identity_images(info, claims):
    """Build local raster previews only after OIDC validation, without fetching URLs."""
    portraits = []
    seen = {}

    def image_value(value, path):
        if not isinstance(value, str) or len(value) > 12_000_000:
            return '[Image preview unavailable: unsupported or oversized value]'
        encoded = value
        if value.startswith('data:'):
            header, separator, encoded = value.partition(',')
            if not separator or not header.lower().endswith(';base64'):
                return '[Image preview unavailable: expected base64 raster image]'
        try:
            raw = base64.b64decode(encoded + '=' * (-len(encoded) % 4), altchars=b'-_', validate=True)
            if not raw or len(raw) > 8_000_000:
                raise ValueError('Image size limit')
            digest = hashlib.sha256(raw).hexdigest()
            if digest in seen:
                return seen[digest]
            with Image.open(BytesIO(raw)) as image:
                mime = {'PNG': 'image/png', 'JPEG': 'image/jpeg',
                        'JPEG2000': 'image/jp2', 'WEBP': 'image/webp'}.get(image.format)
                if not mime or image.width * image.height > 16_000_000:
                    raise ValueError('Unsupported raster format or dimensions')
                image.verify()
                image_format, width, height = image.format, image.width, image.height
            converted = image_format == 'JPEG2000'
            preview = raw
            if converted:
                with Image.open(BytesIO(raw)) as image:
                    output = BytesIO()
                    image.convert('RGB').save(output, format='PNG')
                    preview = output.getvalue()
            portraits.append({'claim': path, 'format': image_format, 'mime': mime,
                              'width': width, 'height': height, 'bytes': len(raw),
                              'converted': converted,
                              'src': 'data:' + ('image/png' if converted else mime) + ';base64,'
                                     + base64.b64encode(preview).decode('ascii')})
            description = f'[Image: {image_format}, {width} × {height} pixels, {len(raw)} bytes]'
            seen[digest] = description
            return description
        except (ValueError, binascii.Error, OSError, UnidentifiedImageError, Image.DecompressionBombError):
            return '[Image preview unavailable: invalid or unsupported raster image]'

    def visit(value, path=''):
        if isinstance(value, dict):
            return {key: image_value(item, f'{path}.{key}'.lstrip('.'))
                    if key.lower() in {'portrait', 'picture'} else visit(item, f'{path}.{key}'.lstrip('.'))
                    for key, item in value.items()}
        if isinstance(value, list):
            return [visit(item, f'{path}[{index}]') for index, item in enumerate(value)]
        return value

    return visit(info), visit(claims), portraits


def read_configuration(settings, key="oidc_bridge"):
    if not settings.secrets_path.is_file():
        return None
    document = json.loads(settings.secrets_path.read_text())
    scenario_name = next(name for name, item in SCENARIOS.items() if item['key'] == key)
    demo = document.get('oidc_bridge_demos', {}).get(settings.target, {}).get(scenario_name)
    if demo is not None:
        return demo
    configured = document.get(key, {}).get(settings.target)
    if configured is not None or key == 'oidc_bridge':
        return configured
    # Known sandbox scenarios have fixed public client references, like Issuer tests.
    # Keep all root secrets private and derive a domain-separated application key.
    base = document.get('oidc_bridge', {}).get(settings.target)
    if not base or not isinstance(base.get('session_secret'), str) or len(base['session_secret']) < 43:
        return None
    scenario_id, scenario = next((name, item) for name, item in SCENARIOS.items() if item['key'] == key)
    suffix = {'pid_email': 'email', 'age': 'age', 'age_branded': 'age-branded', 'pseudonymous': 'pseudonymous'}[scenario_id]
    callback = urlsplit(base.get('redirect_uri', ''))
    return {'issuer': base.get('issuer'),
            'client_id': ('local-' if settings.target == 'local' else '') + 'sandbox-oidc-' + suffix,
            'redirect_uri': urlunsplit((callback.scheme, callback.netloc, scenario['path'] + '/callback', '', '')),
            'auth_method': 'none', 'development': base.get('development', False),
            'session_secret': hmac.new(base['session_secret'].encode(), ('sandbox-' + ('email-application-v1' if scenario_id == 'pid_email' else scenario_id + '-application-v1')).encode(), hashlib.sha256).hexdigest()}


def loopback(host):
    if host == "localhost":
        return True
    try:
        return ipaddress.ip_address(host).is_loopback
    except (TypeError, ValueError):
        return False


class StateStore:
    """Small sandbox-owned temporary store, shared across workers, never Hub Redis."""

    def __init__(self, path, secret):
        from cryptography.fernet import Fernet
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        try:
            fd = os.open(self.path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            os.close(fd)
        except FileExistsError:
            if self.path.stat().st_mode & 0o077:
                raise ValueError("Sandbox OIDC state database requires permissions 0600")
        self.cipher = Fernet(base64.urlsafe_b64encode(hashlib.sha256(secret.encode()).digest()))
        with self.connection() as db:
            db.execute("CREATE TABLE IF NOT EXISTS transactions (state TEXT PRIMARY KEY, payload BLOB, expires INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS results (id TEXT PRIMARY KEY, owner TEXT, payload BLOB, expires INTEGER)")
            db.execute("CREATE TABLE IF NOT EXISTS diagnostics (id TEXT PRIMARY KEY, owner TEXT, payload BLOB, expires INTEGER)")

    def result_put(self, identifier, browser, value):
        with self.connection() as db:
            db.execute("DELETE FROM results WHERE expires<=?", (int(time.time()),))
            db.execute("INSERT INTO results VALUES (?, ?, ?, ?)", (identifier, hashlib.sha256(browser.encode()).hexdigest(),
                self.cipher.encrypt(json.dumps(value).encode()), int(time.time()) + 600))

    def result_get(self, identifier, browser):
        with self.connection() as db:
            row = db.execute("SELECT payload FROM results WHERE id=? AND owner=? AND expires>?",
                (identifier, hashlib.sha256(browser.encode()).hexdigest(), int(time.time()))).fetchone()
            return json.loads(self.cipher.decrypt(row[0])) if row else None

    def trace_get(self, identifier, browser):
        with self.connection() as db:
            row = db.execute("SELECT payload FROM diagnostics WHERE id=? AND owner=? AND expires>?",
                             (identifier, hashlib.sha256(browser.encode()).hexdigest(), int(time.time()))).fetchone()
            return json.loads(self.cipher.decrypt(row[0])) if row else None

    def trace_put(self, identifier, browser, trace):
        with self.connection() as db:
            db.execute("DELETE FROM diagnostics WHERE expires<=?", (int(time.time()),))
            db.execute("INSERT OR REPLACE INTO diagnostics VALUES (?, ?, ?, ?)", (
                identifier, hashlib.sha256(browser.encode()).hexdigest(),
                self.cipher.encrypt(json.dumps(trace).encode()), int(time.time()) + 600))

    @contextmanager
    def connection(self):
        db = sqlite3.connect(self.path, timeout=5)
        try:
            with db:
                yield db
        finally:
            db.close()

    def put(self, state, data):
        with self.connection() as db:
            db.execute("DELETE FROM transactions WHERE expires < ?", (int(time.time()),))
            db.execute("INSERT INTO transactions VALUES (?, ?, ?)", (
                state, self.cipher.encrypt(json.dumps(data).encode()), int(time.time()) + (900 if data.get('email_requested') else 300)))

    def take(self, state, browser):
        with self.connection() as db:
            db.execute("BEGIN IMMEDIATE")
            row = db.execute("SELECT payload, expires FROM transactions WHERE state = ?", (state,)).fetchone()
            if not row or row[1] <= time.time():
                raise ValueError("Login state expired or already used")
            data = json.loads(self.cipher.decrypt(row[0]))
            if not secrets.compare_digest(data["browser"], browser):
                raise ValueError("Return in the browser that started this test")
            db.execute("DELETE FROM transactions WHERE state = ?", (state,))
            return data


def create_bridge_blueprint(settings, *, configuration=None, state_path=None, email_application=False, scenario=None):
    scenario_id = scenario or ('pid_email' if email_application else 'pid')
    if scenario_id not in SCENARIOS:
        raise ValueError("Unknown OIDC demonstration")
    selected = SCENARIOS[scenario_id]
    email_application = scenario_id == 'pid_email'
    age_application = scenario_id in {'age', 'age_branded'}
    pseudonymous_application = scenario_id == 'pseudonymous'
    base_path, config_key = selected['path'], selected['key']
    blueprint = Blueprint({'pid': 'bridge_test', 'pid_email': 'bridge_email_test', 'age': 'bridge_age_test', 'age_branded': 'bridge_age_branded_test', 'pseudonymous': 'bridge_pseudonymous_test'}[scenario_id], __name__)
    config = configuration if configuration is not None else read_configuration(settings, config_key)
    serializer = store = None
    development = bool(config and config.get("development", False))
    suffix = {'pid': '', 'pid_email': '_email', 'age': '_age', 'age_branded': '_age_branded', 'pseudonymous': '_pseudonymous'}[scenario_id]
    cookie_name = ('sandbox_oidc_local' if development else '__Host-sandbox_oidc') + suffix
    if config:
        if not isinstance(config, dict) or not all(config.get(k) for k in
                                                 ("issuer", "client_id", "redirect_uri", "session_secret")):
            raise ValueError("Incomplete sandbox OIDC client configuration")
        if len(config["session_secret"]) < 43:
            raise ValueError("Sandbox OIDC session_secret requires random 256-bit material")
        issuer = config["issuer"].rstrip("/")
        parsed = urlsplit(issuer)
        if (not (parsed.scheme == "https" or development and parsed.scheme == "http" and loopback(parsed.hostname)) or
                parsed.path or parsed.query or parsed.fragment or parsed.username):
            raise ValueError("Sandbox OIDC issuer requires an HTTPS origin")
        callback = urlsplit(config["redirect_uri"])
        if (not (callback.scheme == "https" or development and callback.scheme == "http" and loopback(callback.hostname)) or
                callback.query or callback.fragment or callback.username or callback.path != base_path + "/callback"):
            raise ValueError("Register an explicit HTTPS " + base_path + "/callback URI")
        if development and not (loopback(parsed.hostname) and loopback(callback.hostname)):
            raise ValueError("Development OIDC configuration must use loopback only")
        if config.get("auth_method", "none") not in {"none", "client_secret_basic", "client_secret_post"}:
            raise ValueError("Invalid sandbox OIDC client authentication method")
        if config.get("auth_method", "none") != "none" and not config.get("client_secret"):
            raise ValueError("Sandbox confidential OIDC client requires a client_secret")
        serializer = URLSafeTimedSerializer(config["session_secret"], salt="sandbox-oidc" + suffix.replace("_", "-") + "-browser-v1")
        store = StateStore(state_path or Path(__file__).parent / ("sandbox_data/oidc-bridge" + suffix.replace("_", "-") + "-state.sqlite3"), config["session_secret"])

    def browser_id():
        try:
            return serializer.loads(request.cookies.get(cookie_name, ""), max_age=900)
        except BadSignature:
            return None

    def csrf(browser):
        return hmac.new(config["session_secret"].encode(), ("csrf:" + browser).encode(), hashlib.sha256).hexdigest()

    def prepare_login():
        if not config:
            return None, None
        browser = browser_id() or secrets.token_urlsafe(32)
        return csrf(browser), {"key": cookie_name, "value": serializer.dumps(browser), "max_age": 900,
                               "secure": not development, "httponly": True, "samesite": "Lax", "path": "/"}

    @blueprint.record_once
    def register_launcher(state):
        # Each card retains its own client cookie and CSRF token, including without JS.
        state.app.extensions.setdefault('sandbox_oidc_launchers', {})[scenario_id] = prepare_login

    def entry_context():
        # Callback/result pages use the browser-bound transaction snapshot only.
        if hasattr(g, 'demo_entry'):
            return g.demo_entry if g.demo_entry in {'connectors', 'sandbox'} else 'sandbox'
        values = request.form if request.method == 'POST' else request.args
        value = values.get('entry') if len(values.getlist('entry')) == 1 else None
        return value if value in {'connectors', 'sandbox'} else 'sandbox'

    @blueprint.context_processor
    def trace_link():
        entry = entry_context()
        def demo_link(path, fragment=None):
            return path + ('?' + urlencode({'entry': entry}) if entry else '') + ('#' + fragment if fragment else '')
        return {"trace_id": getattr(g, "oidc_trace_id", None), "base_path": base_path,
                "config_key": config_key, "email_application": email_application,
                "age_application": age_application, "pseudonymous_application": pseudonymous_application, "branded": scenario_id == "age_branded",
                "scenario_id": scenario_id, "scenario": selected, "scenarios": SCENARIOS,
                "callback_uri": config.get("redirect_uri") if config else None,
                "navigation_entry": entry, "connectors_home": CONNECTORS_HOME[settings.target],
                "demo_link": demo_link}

    def event(stage, outcome, details=None):
        identifier, browser = getattr(g, "oidc_trace_id", None), browser_id()
        if not identifier or not browser:
            return
        trace = store.trace_get(identifier, browser)
        if trace is None:
            return
        trace["events"] = (trace["events"] + [{"time": int(time.time()), "stage": stage,
                          "outcome": outcome, **({"details": details} if details else {})}])[-80:]
        store.trace_put(identifier, browser, trace)

    @blueprint.get("/trace/<identifier>")
    def download_trace(identifier):
        browser = browser_id() if config else None
        trace = store.trace_get(identifier, browser) if browser else None
        if trace is None:
            abort(404)
        response = jsonify(trace)
        response.headers["Content-Disposition"] = 'attachment; filename="oidc-client-trace.json"'
        return response

    def protocol_json(method, url, *, data=None, headers=None, auth=None, stage="provider_http"):
        g.oidc_stage = stage
        parsed = urlsplit(url)
        if parsed.scheme + "://" + parsed.netloc != issuer or parsed.fragment or parsed.username:
            raise ValueError("Provider endpoint is outside the configured issuer origin")
        response = requests.request(method, url, data=data, headers=headers, auth=auth,
                                    timeout=10, allow_redirects=False)
        event(stage, "http_response", {"http_status": response.status_code})
        if response.status_code != 200 or len(response.content) > 512_000:
            try:
                error = response.json().get("error")
            except (ValueError, AttributeError):
                error = None
            if isinstance(error, str) and error in {"invalid_client", "invalid_grant", "invalid_request", "invalid_scope", "temporarily_unavailable", "server_error"}:
                event(stage, "rejected", {"code": error})
            raise ValueError("OIDC provider request failed")
        body = response.json()
        if not isinstance(body, dict):
            raise ValueError("Invalid OIDC provider response")
        return body

    def discovery():
        metadata = protocol_json("GET", issuer + "/.well-known/openid-configuration", stage="discovery")
        if metadata.get("issuer") != issuer or "S256" not in metadata.get("code_challenge_methods_supported", []):
            raise ValueError("Provider issuer or PKCE discovery is invalid")
        for name in ("authorization_endpoint", "token_endpoint", "userinfo_endpoint", "jwks_uri"):
            endpoint = urlsplit(metadata.get(name, ""))
            if endpoint.scheme + "://" + endpoint.netloc != issuer or endpoint.username or endpoint.fragment:
                raise ValueError("Invalid discovered provider endpoint")
        return metadata

    @blueprint.before_request
    def protect_development():
        if development and not (loopback(request.remote_addr) and loopback(urlsplit(request.host_url).hostname)):
            abort(400, "Local OIDC development tests require loopback")

    @blueprint.after_request
    def private(response):
        response.headers["Cache-Control"] = "no-store"
        response.headers["Referrer-Policy"] = "no-referrer"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Cross-Origin-Opener-Policy"] = "same-origin-allow-popups"
        response.headers["X-Content-Type-Options"] = "nosniff"
        return response

    @blueprint.get('/assets/<filename>')
    def assets(filename):
        allowed = {'bridge-demos.js': 'js', 'bridge-demos.css': 'css', 'northstar-events.png': 'img'}
        if filename not in allowed:
            abort(404)
        return send_from_directory(Path(__file__).parent / 'sandbox_data/static' / allowed[filename], filename)

    @blueprint.get('/result/<identifier>')
    def result(identifier):
        browser = browser_id() if config else None
        saved = store.result_get(identifier, browser) if browser else None
        if saved is None:
            abort(404)
        g.demo_entry = saved.pop('navigation_entry', None)
        return render_template_string(PAGE, configured=True, **saved)

    @blueprint.get("/")
    def index():
        launchers = current_app.extensions['sandbox_oidc_launchers']
        names = [key for key in SCENARIOS if key != 'pseudonymous'] if scenario_id == 'pid' else [scenario_id]
        tokens, cookies = {}, []
        for name in names:
            if name in launchers:
                token, cookie = launchers[name]()
                tokens[name] = token
                if cookie:
                    cookies.append(cookie)
        response = make_response(render_template_string(PAGE, configured=bool(config), target=settings.target,
                                                       issuer=config["issuer"] if config else None,
                                                       csrf=tokens.get(scenario_id), launch_tokens=tokens))
        for cookie in cookies:
            response.set_cookie(**cookie)
        return response

    @blueprint.post("/start")
    def start():
        if not config:
            abort(503, "Configure the sandbox OIDC client first")
        browser = browser_id()
        if not browser or not secrets.compare_digest(request.form.get("csrf", ""), csrf(browser)):
            abort(400, "Invalid form token")
        mode, flow = request.form.get('mode', 'redirect'), request.form.get('flow', '')
        import re
        if mode not in {'redirect', 'popup'} or mode == 'popup' and (scenario_id != 'age_branded' or not re.fullmatch(r'[a-f0-9]{32}', flow)):
            abort(400, 'Invalid display mode')
        state, nonce = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        g.oidc_trace_id = hashlib.sha256(state.encode()).hexdigest()[:16]
        store.trace_put(g.oidc_trace_id, browser, {"version": 1, "component": "oidc_client",
                        "correlation": g.oidc_trace_id, "events": []})
        event("authorization", "started", {"pkce_method": "S256", "auth_method": config.get("auth_method", "none")})
        try:
            metadata = discovery()
            if email_application and 'email' not in metadata.get('scopes_supported', []):
                event('email_capability', 'unavailable')
                return render_template_string(PAGE, configured=True,
                    error='Discovery is available, but this bridge has not enabled email verification. Configure SMTP in the bridge and restart it.'), 503
            verifier = secrets.token_urlsafe(48)
            store.put(state, {"browser": browser, "nonce": nonce, "verifier": verifier, 'email_requested': email_application, 'age_requested': age_application, 'pseudonymous_requested': pseudonymous_application, 'popup_flow': flow if mode == 'popup' else None, 'navigation_entry': entry_context()})
            params = {"client_id": config["client_id"], "redirect_uri": config["redirect_uri"],
                      "response_type": "code", "response_mode": "query", "scope": selected["scope"],
                      "state": state, "nonce": nonce, "code_challenge_method": "S256",
                      "code_challenge": base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()}
            return redirect(metadata["authorization_endpoint"] + "?" + urlencode(params))
        except (requests.RequestException, ValueError):
            event("discovery", "failed")
            return render_template_string(PAGE, configured=True, error="Provider discovery is unavailable or invalid."), 502

    def complete(pending, *, result=None, error=None):
        g.demo_entry = pending.get('navigation_entry') if pending else None
        if pending and pending.get('popup_flow'):
            identifier = secrets.token_urlsafe(32)
            store.result_put(identifier, browser_id(), {'result': result, 'error': error, 'navigation_entry': g.demo_entry})
            return render_template_string(POPUP_PAGE, flow=pending['popup_flow'], result_id=identifier)
        return render_template_string(PAGE, configured=True, result=result, error=error), (400 if error else 200)

    @blueprint.route("/callback", methods=["GET", "POST"])
    def callback():
        g.demo_entry = None  # Never trust a callback query parameter as navigation state.
        if not config or not browser_id():
            abort(400, "Return in the browser that started this test")
        params = request.args if request.method == "GET" else request.form
        if any(len(params.getlist(k)) != 1 for k in params) or len(params.get("state", "")) > 256:
            abort(400, "Invalid callback parameters")
        g.oidc_trace_id = hashlib.sha256(params.get("state", "").encode()).hexdigest()[:16]
        g.oidc_stage = "callback_state"
        pending = None
        try:
            pending = store.take(params.get("state", ""), browser_id())
            event("callback_state", "valid")
            if params.get("error") or not params.get("code"):
                error = params.get("error")
                event("authorization", "rejected", {"error": error if error in {
                    "access_denied", "temporarily_unavailable", "invalid_request", "invalid_scope",
                    "unauthorized_client", "server_error", "login_required"} else "provider_error"})
                if error == 'access_denied':
                    return complete(pending, error='Verification cancelled. You can start again.')
                raise ValueError("Authentication was declined")
            metadata = discovery()
            payload = {"grant_type": "authorization_code", "code": params["code"],
                       "redirect_uri": config["redirect_uri"], "client_id": config["client_id"],
                       "code_verifier": pending["verifier"]}
            method = config.get("auth_method", "none")
            auth = None
            if method == "client_secret_basic":
                auth = (config["client_id"], config["client_secret"])
            elif method == "client_secret_post":
                payload["client_secret"] = config["client_secret"]
            token = protocol_json("POST", metadata["token_endpoint"], data=payload, auth=auth, stage="token_exchange")
            from joserfc import jwt
            from joserfc.jwk import KeySet
            keys = KeySet.import_key_set(protocol_json("GET", metadata["jwks_uri"], stage="jwks"))
            g.oidc_stage = "id_token_signature"
            decoded = jwt.decode(token["id_token"], keys, algorithms=["RS256"])
            event("id_token_signature", "valid")
            g.oidc_stage = "id_token_claims"
            claims = decoded.claims
            jwt.JWTClaimsRegistry(iss={"essential": True, "value": issuer},
                                  sub={"essential": True}, aud={"essential": True},
                                  exp={"essential": True}, iat={"essential": True},
                                  nonce={"essential": True, "value": pending["nonce"]}).validate(claims)
            audience = claims["aud"]
            if (not isinstance(claims["sub"], str) or not claims["sub"] or
                    not (audience == config["client_id"] or
                         isinstance(audience, list) and config["client_id"] in audience) or
                    isinstance(audience, list) and len(audience) > 1 and claims.get("azp") != config["client_id"] or
                    claims["iat"] > time.time() + 30):
                raise ValueError("Invalid ID Token claims")
            if "at_hash" in claims:
                expected = base64.urlsafe_b64encode(hashlib.sha256(token["access_token"].encode()).digest()[:16]).rstrip(b"=").decode()
                if not secrets.compare_digest(expected, claims["at_hash"]):
                    raise ValueError("Invalid access token binding")
            event("id_token_claims", "valid")
            info = protocol_json("GET", metadata["userinfo_endpoint"],
                                 headers={"Authorization": "Bearer " + token["access_token"]}, stage="userinfo")
            g.oidc_stage = "userinfo_subject"
            if info.get("sub") != claims["sub"]:
                raise ValueError("UserInfo subject mismatch")
            event("userinfo_subject", "valid")
            if pending.get('email_requested'):
                g.oidc_stage = 'email_claims'
                if (not isinstance(claims.get('email'), str) or '@' not in claims['email']
                        or claims.get('email_verified') is not True or info.get('email_verified') is not True
                        or info.get('email') != claims['email']):
                    raise ValueError('Verified email claims are missing or inconsistent')
                event('email_claims', 'valid')
            if pending.get('pseudonymous_requested'):
                g.oidc_stage = 'pseudonymous_claims'
                protocol = {'iss', 'sub', 'aud', 'exp', 'iat', 'nonce', 'auth_time', 'at_hash',
                            'azp', 'acr', 'amr', 'nbf', 'jti', 'sid', 'c_hash', 's_hash'}
                if set(claims) - protocol or set(info) != {'sub'}:
                    raise ValueError('Subject-only authentication returned extra attributes')
                event('pseudonymous_claims', 'valid')
                # Display the validated subject only; raw tokens stay private.
                visible = visible_info = {'sub': claims['sub']}
            elif pending.get('age_requested'):
                g.oidc_stage = 'age_claims'
                if claims.get('age_over_18') is not True or info.get('age_over_18') is not True:
                    raise ValueError('Verified age eligibility is missing')
                event('age_claims', 'valid')
                # A broken provider must not turn an age demo into an identity display.
                visible = {'age_over_18': True}
                visible_info = visible
            else:
                protocol = {'iss', 'aud', 'exp', 'iat', 'nonce', 'auth_time', 'at_hash',
                            'azp', 'acr', 'amr', 'nbf', 'jti', 'sid', 'c_hash', 's_hash'}
                visible = {k: v for k, v in claims.items() if k not in protocol}
                visible_info = dict(info)
                visible['sub'] = claims['sub']
                visible_info['sub'] = info['sub']
            visible_info, visible, portraits = present_identity_images(visible_info, visible)
            event("authentication", "completed")
            return complete(pending, result={**({"sub": claims["sub"]} if not age_application else {}), "info": visible_info, "portraits": portraits,
                "claims": json.dumps(visible, indent=2, ensure_ascii=False),
                "userinfo": json.dumps(visible_info, indent=2, ensure_ascii=False)})
        except Exception:
            event(getattr(g, "oidc_stage", "authentication"), "failed")
            # This is a test client, but neither JWT errors nor provider payloads may leak tokens.
            return complete(pending, error="OIDC authentication failed validation or expired. Start a new login.")

    return blueprint
