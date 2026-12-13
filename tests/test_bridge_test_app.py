import base64
import hashlib
import json
from pathlib import Path
import re
import secrets
import time
from types import SimpleNamespace
from urllib.parse import parse_qs, urlsplit

from flask import Flask
from joserfc import jwt
from joserfc.jwk import RSAKey
import pytest

from sandbox_common import SandboxSettings
from test_bridge_app import create_bridge_blueprint


@pytest.fixture
def oidc_client(tmp_path, monkeypatch):
    key = RSAKey.generate_key(2048, parameters={"kid": "test-provider-key"})
    config = {"issuer": "https://login.example", "client_id": "sandbox-oidc",
              "redirect_uri": "https://sandbox.example/bridge/callback", "auth_method": "none",
              "session_secret": secrets.token_urlsafe(48)}
    application = Flask(__name__)
    settings = SandboxSettings(target="local", hub_api_base_url="https://unused.example", api_key="unused",
                               secrets_path=tmp_path / "absent.json")
    application.register_blueprint(create_bridge_blueprint(settings, configuration=config,
                                  state_path=tmp_path / "state.sqlite3"), url_prefix="/bridge")
    email_config = dict(config, client_id='sandbox-oidc-email',
                        redirect_uri='https://sandbox.example/bridge-email/callback',
                        session_secret=secrets.token_urlsafe(48))
    application.register_blueprint(create_bridge_blueprint(settings, configuration=email_config,
                                  state_path=tmp_path / 'email-state.sqlite3', email_application=True), url_prefix='/bridge-email')
    for scenario, path in [('age', '/bridge-age'), ('age_branded', '/bridge-age-branded'), ('pseudonymous', '/bridge-pseudonymous')]:
        age_config = dict(config, client_id='sandbox-' + scenario, redirect_uri='https://sandbox.example' + path + '/callback', session_secret=secrets.token_urlsafe(48))
        application.register_blueprint(create_bridge_blueprint(settings, configuration=age_config,
            state_path=tmp_path / (scenario + '.sqlite3'), scenario=scenario), url_prefix=path)
    context = {"key": key, "calls": [], "nonce": None, "bad_signature": False, "wrong_sub": False, "email_claims": False, "email_verified": True}
    metadata = {"issuer": config["issuer"], "code_challenge_methods_supported": ["S256"], "scopes_supported": ["openid", "profile", "email"],
                "authorization_endpoint": config["issuer"] + "/authorize",
                "token_endpoint": config["issuer"] + "/token", "userinfo_endpoint": config["issuer"] + "/userinfo",
                "jwks_uri": config["issuer"] + "/jwks"}

    def http(method, url, **kwargs):
        context["calls"].append((method, url, kwargs))
        path = urlsplit(url).path
        if path.endswith("openid-configuration"):
            result = metadata
        elif path == "/jwks":
            result = {"keys": [key.as_dict(private=False)]}
        elif path == "/token":
            assert kwargs["data"]["code_verifier"]
            now = int(time.time())
            access = "test-access-token-only"
            claims = {"iss": config["issuer"], "sub": "pairwise-test-sub", "aud": kwargs["data"]["client_id"],
                      "iat": now, "exp": now + 300, "nonce": context["nonce"], "given_name": "Jane",
                      "at_hash": base64.urlsafe_b64encode(hashlib.sha256(access.encode()).digest()[:16]).rstrip(b"=").decode()}
            if context.get('subject_only'):
                claims.pop('given_name', None)
                claims.update(context.get('extra_id_claims', {}))
            claims.update(context.get('identity_claims', {}))
            if context.get('age_claims') is not None:
                claims.update(age_over_18=context['age_claims'])
            if context['email_claims']:
                claims.update(email='contact@example.org', email_verified=context['email_verified'])
            signing = RSAKey.generate_key(2048) if context["bad_signature"] else key
            result = {"access_token": access, "id_token": jwt.encode({"alg": "RS256", "kid": key.kid}, claims, signing)}
        elif path == "/userinfo":
            assert kwargs["headers"]["Authorization"] == "Bearer test-access-token-only"
            result = {"sub": "wrong" if context["wrong_sub"] else "pairwise-test-sub", "given_name": "Jane"}
            if context.get('subject_only'):
                result.pop('given_name', None)
                result.update(context.get('extra_userinfo', {}))
            result.update(context.get('identity_claims', {}))
            if context.get('age_claims') is not None:
                result.update(age_over_18=context['age_claims'])
            if context['email_claims']:
                result.update(email='contact@example.org', email_verified=context['email_verified'])
        else:
            raise AssertionError("Unexpected HTTP endpoint")
        return SimpleNamespace(status_code=200, content=json.dumps(result).encode(), json=lambda: result)

    monkeypatch.setattr("test_bridge_app.requests.request", http)
    return application, context


def start(application, context, scenario="pid"):
    client = application.test_client()
    prefix = {'pid': '/bridge', 'pid_email': '/bridge-email', 'pseudonymous': '/bridge-pseudonymous'}[scenario]
    context['subject_only'] = scenario == 'pseudonymous'
    page = client.get(prefix + '/', base_url="https://sandbox.example").get_data(as_text=True)
    assert ("Launch example" if scenario == 'pid' else "Login with EUDI Wallet") in page
    csrf = re.search(r'name="csrf" value="([^"]+)"', page).group(1)
    response = client.post(prefix + "/start", data={"csrf": csrf}, base_url="https://sandbox.example")
    assert response.status_code == 302
    values = parse_qs(urlsplit(response.headers["Location"]).query)
    assert values["code_challenge_method"] == ["S256"]
    assert "code_verifier" not in values
    context["nonce"] = values["nonce"][0]
    return client, prefix + "/callback?state=" + values["state"][0] + "&code=test-code"


def test_discovery_pkce_token_signature_and_userinfo(oidc_client):
    application, context = oidc_client
    client, callback = start(application, context)
    response = client.get(callback, base_url="https://sandbox.example")
    assert response.status_code == 200
    assert b"OIDC authentication validated" in response.data
    assert b"Jane" in response.data
    assert b"pairwise-test-sub" in response.data
    assert b"test-access-token-only" not in response.data
    assert all("X-API-Key" not in (kwargs.get("headers") or {}) for _, _, kwargs in context["calls"])
    assert client.get(callback, base_url="https://sandbox.example").status_code == 400


@pytest.mark.parametrize("tamper", ["bad_signature", "wrong_sub", "nonce"])
def test_invalid_oidc_response_refused(oidc_client, tamper):
    application, context = oidc_client
    client, callback = start(application, context)
    context[tamper] = "incorrect-nonce" if tamper == "nonce" else True
    response = client.get(callback, base_url="https://sandbox.example")
    assert response.status_code == 400
    assert b"OIDC authentication validated" not in response.data


def test_wrong_browser_cannot_consume_transaction(oidc_client):
    application, context = oidc_client
    client, callback = start(application, context)
    stranger = application.test_client()
    stranger.get("/bridge/", base_url="https://sandbox.example")
    assert stranger.get(callback, base_url="https://sandbox.example").status_code == 400
    assert client.get(callback, base_url="https://sandbox.example").status_code == 200


def test_client_trace_download_correlates_and_redacts_tokens(oidc_client):
    application, context = oidc_client
    client, callback = start(application, context)
    state = parse_qs(urlsplit(callback).query)['state'][0]
    response = client.get(callback, base_url='https://sandbox.example')
    match = re.search(r'href="(/bridge/trace/[a-f0-9]+)"', response.text)
    assert match
    trace = client.get(match.group(1), base_url='https://sandbox.example')
    assert trace.status_code == 200 and 'attachment' in trace.headers['Content-Disposition']
    assert trace.json['correlation'] == hashlib.sha256(state.encode()).hexdigest()[:16]
    assert trace.json['events'][-1]['outcome'] == 'completed'
    for secret in [state, context['nonce'], 'Jane', 'pairwise-test-sub', 'test-access-token-only', 'test-code']:
        assert secret not in trace.text
    assert application.test_client().get(match.group(1), base_url='https://sandbox.example').status_code == 404


def test_client_trace_identifies_invalid_id_token_stage(oidc_client):
    application, context = oidc_client
    client, callback = start(application, context)
    context['bad_signature'] = True
    response = client.get(callback, base_url='https://sandbox.example')
    match = re.search(r'href="(/bridge/trace/[a-f0-9]+)"', response.text)
    trace = client.get(match.group(1), base_url='https://sandbox.example').json
    assert trace['events'][-1]['stage'] == 'id_token_signature'
    assert trace['events'][-1]['outcome'] == 'failed'


def test_sandbox_offers_pid_and_pid_email_paths(oidc_client):
    application, context = oidc_client
    page = application.test_client().get('/bridge/', base_url='https://sandbox.example').text
    assert 'Launch example' in page and 'action="/bridge-email/start"' in page
    email_page = application.test_client().get('/bridge-email/', base_url='https://sandbox.example').text
    assert 'Login with EUDI Wallet + verified email' in email_page


@pytest.mark.parametrize('verified,status', [(True, 200), (False, 400), ('true', 400)])
def test_sandbox_email_path_checks_signed_and_userinfo_claims(oidc_client, verified, status):
    application, context = oidc_client
    context.update(email_claims=True, email_verified=verified)
    client, callback = start(application, context, scenario='pid_email')
    response = client.get(callback, base_url='https://sandbox.example')
    assert response.status_code == status
    if status == 200:
        assert 'contact@example.org' in response.text
    trace_link = re.search(r'href="(/bridge(?:-email)?/trace/[^"]+)"', response.text).group(1)
    trace = client.get(trace_link, base_url='https://sandbox.example').json
    assert 'contact@example.org' not in json.dumps(trace)
    assert any(event['stage'] == 'email_claims' for event in trace['events'])


def test_two_applications_have_distinct_clients_cookies_and_state(oidc_client):
    application, context = oidc_client
    client, callback = start(application, context)
    page = client.get('/bridge-email/', base_url='https://sandbox.example')
    assert '__Host-sandbox_oidc_email=' in page.headers['Set-Cookie']
    csrf = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    response = client.post('/bridge-email/start', data={'csrf': csrf}, base_url='https://sandbox.example')
    values = parse_qs(urlsplit(response.location).query)
    assert values['client_id'] == ['sandbox-oidc-email']
    assert values['redirect_uri'] == ['https://sandbox.example/bridge-email/callback']
    assert values['scope'] == ['openid profile email']
    # The independent application's callback cannot consume the PID-only state.
    wrong = callback.replace('/bridge/callback', '/bridge-email/callback')
    assert client.get(wrong, base_url='https://sandbox.example').status_code == 400
    assert client.get(callback, base_url='https://sandbox.example').status_code == 200


def test_email_application_defaults_do_not_require_another_private_config(tmp_path):
    from test_bridge_app import read_configuration
    settings = SandboxSettings(target='aws', hub_api_base_url='https://unused.example', api_key='unused',
                               secrets_path=tmp_path / 'private.json')
    base = {'issuer': 'https://login.example', 'client_id': 'sandbox-oidc',
            'redirect_uri': 'https://sandbox.example/bridge/callback', 'session_secret': secrets.token_urlsafe(48),
            'auth_method': 'client_secret_basic', 'client_secret': 'MUST_NOT_COPY'}
    settings.secrets_path.write_text(json.dumps({'oidc_bridge': {'aws': base}}))
    derived = read_configuration(settings, 'oidc_bridge_email')
    assert derived['client_id'] == 'sandbox-oidc-email'
    assert derived['redirect_uri'] == 'https://sandbox.example/bridge-email/callback'
    assert derived['auth_method'] == 'none' and 'client_secret' not in derived
    assert derived['session_secret'] != base['session_secret']
    assert read_configuration(settings, 'oidc_bridge_email') == derived
    explicit = dict(derived, client_id='custom-email-client')
    settings.secrets_path.write_text(json.dumps({'oidc_bridge': {'aws': base}, 'oidc_bridge_email': {'aws': explicit}}))
    assert read_configuration(settings, 'oidc_bridge_email') == explicit


def test_email_scope_unavailable_is_distinguished_from_discovery_failure(oidc_client, monkeypatch):
    import test_bridge_app
    application, _ = oidc_client
    original = test_bridge_app.requests.request
    def without_email(method, url, **kwargs):
        response = original(method, url, **kwargs)
        if url.endswith('/.well-known/openid-configuration'):
            metadata = dict(response.json(), scopes_supported=['openid', 'profile'])
            return SimpleNamespace(status_code=200, content=json.dumps(metadata).encode(), json=lambda: metadata)
        return response
    monkeypatch.setattr(test_bridge_app.requests, 'request', without_email)
    client = application.test_client()
    page = client.get('/bridge-email/', base_url='https://sandbox.example')
    csrf = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    response = client.post('/bridge-email/start', data={'csrf': csrf}, base_url='https://sandbox.example')
    assert response.status_code == 503
    assert 'Discovery is available' in response.text and 'Configure SMTP' in response.text
    assert 'Provider discovery is unavailable or invalid' not in response.text


@pytest.mark.parametrize('scenario,path', [('age', '/bridge-age'), ('age_branded', '/bridge-age-branded')])
@pytest.mark.parametrize('eligible,status', [(True, 200), (False, 400), ('true', 400), (None, 400)])
def test_age_requires_signed_and_userinfo_boolean_without_identity(oidc_client, scenario, path, eligible, status):
    app, context = oidc_client
    context['age_claims'] = eligible
    client = app.test_client()
    page = client.get(path + '/', base_url='https://sandbox.example')
    token = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    started = client.post(path + '/start', base_url='https://sandbox.example', data={'csrf': token})
    params = parse_qs(urlsplit(started.location).query)
    assert params['scope'] == ['openid age_verification']
    assert params['redirect_uri'] == ['https://sandbox.example' + path + '/callback']
    context['nonce'] = params['nonce'][0]
    result = client.get(path + '/callback?state=' + params['state'][0] + '&code=test-code', base_url='https://sandbox.example')
    assert result.status_code == status
    if status == 200:
        assert 'Age eligibility confirmed' in result.text
        assert 'Jane' not in result.text and 'pairwise-test-sub' not in result.text
        assert 'Technical details' in result.text


def test_branded_popup_uses_backend_result_bound_to_browser(oidc_client):
    app, context = oidc_client
    context['age_claims'] = True
    client = app.test_client()
    prefix = '/bridge-age-branded'
    page = client.get(prefix + '/', base_url='https://sandbox.example')
    token = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    assert 'data-popup' in page.text
    assert client.post(prefix + '/start', data={'csrf': token, 'mode': 'popup', 'flow': 'bad'}, base_url='https://sandbox.example').status_code == 400
    flow = 'a' * 32
    response = client.post(prefix + '/start', data={'csrf': token, 'mode': 'popup', 'flow': flow}, base_url='https://sandbox.example')
    params = parse_qs(urlsplit(response.location).query)
    context['nonce'] = params['nonce'][0]
    callback = prefix + '/callback?state=' + params['state'][0] + '&code=test-code'
    response = client.get(callback, base_url='https://sandbox.example')
    assert response.status_code == 200 and 'data-wallet-complete' in response.text
    assert flow in response.text
    for value in [params['state'][0], context['nonce'], 'test-code', 'test-access-token-only', 'Jane']:
        assert value not in response.text
    identifier = re.search(r'data-result="([^"]+)"', response.text).group(1)
    result_url = prefix + '/result/' + identifier
    assert 'Age eligibility confirmed' in client.get(result_url, base_url='https://sandbox.example').text
    assert app.test_client().get(result_url, base_url='https://sandbox.example').status_code == 404
    assert client.get(callback, base_url='https://sandbox.example').status_code == 400
    assert client.get('/bridge-age/result/' + identifier, base_url='https://sandbox.example').status_code == 404


def test_four_demos_and_assets_are_available_without_configuration(tmp_path):
    settings = SandboxSettings(target='aws', hub_api_base_url='https://unused.example', api_key='', secrets_path=tmp_path/'missing')
    app = Flask(__name__)
    app.register_blueprint(create_bridge_blueprint(settings), url_prefix='/bridge')
    client = app.test_client()
    page = client.get('/bridge/').text
    assert 'Wallet connection demos' in page
    assert 'Pseudonymous' not in page
    assert '/bridge-pseudonymous/' not in page
    assert page.count('class="demo-card"') == 4
    assert re.findall(r'class="number">(\d+)</span>', page) == ['01', '02', '03', '04']
    assert 'href="/bridge-age/?entry=sandbox"' in page and 'href="/bridge-age-branded/?entry=sandbox"' in page
    assert 'Client setup required' in page
    for asset in ['bridge-demos.css', 'bridge-demos.js', 'northstar-events.png']:
        assert client.get('/bridge/assets/' + asset).status_code == 200
    assert client.get('/bridge/assets/secret.json').status_code == 404


@pytest.mark.parametrize('entry', ['sandbox', 'connectors'])
@pytest.mark.parametrize('prefix,scope', [
    ('/bridge', 'openid profile'),
    ('/bridge-email', 'openid profile email'),
    ('/bridge-age', 'openid age_verification'),
    ('/bridge-age-branded', 'openid age_verification'),
])
def test_catalogue_buttons_start_each_client_directly_with_isolated_csrf(oidc_client, prefix, scope, entry):
    app, context = oidc_client
    browser = app.test_client()
    page = browser.get('/bridge/?entry=' + entry, base_url='https://sandbox.example')
    forms = dict(re.findall(r'<form method="post" action="([^"]+)"[^>]*>(.*?)</form>', page.text, re.DOTALL))
    assert len(forms) == 4
    assert '<section id="login"' not in page.text
    assert 'id="login"' in page.text  # Existing direct identity links still work.
    assert context['calls'] == []  # Viewing cards does not start any verification.
    tokens = [re.search(r'name="csrf" value="([^"]+)"', form).group(1) for form in forms.values()]
    assert len(set(tokens)) == 4
    fields = dict(re.findall(r'<input type="hidden" name="([^"]+)" value="([^"]*)">', forms[prefix + '/start']))
    assert fields['entry'] == entry and fields['mode'] == 'redirect'
    bad_token = next(token for token in tokens if token != fields['csrf'])
    assert browser.post(prefix + '/start', data={**fields, 'csrf': bad_token}, base_url='https://sandbox.example').status_code == 400
    assert app.test_client().post(prefix + '/start', data=fields, base_url='https://sandbox.example').status_code == 400
    started = browser.post(prefix + '/start', data=fields, base_url='https://sandbox.example')
    assert started.status_code == 302
    params = parse_qs(urlsplit(started.location).query)
    assert params['scope'] == [scope]
    assert params['redirect_uri'] == ['https://sandbox.example' + prefix + '/callback']
    assert params['code_challenge_method'] == ['S256']
    context['nonce'] = params['nonce'][0]
    context['email_claims'] = prefix == '/bridge-email'
    context['age_claims'] = True if prefix.startswith('/bridge-age') else None
    returned = browser.get(prefix + '/callback?state=' + params['state'][0] + '&code=test-code', base_url='https://sandbox.example')
    assert returned.status_code == 200
    assert ('Back to Wallet Connectors' in returned.text) is (entry == 'connectors')


@pytest.mark.parametrize('prefix', ['/bridge', '/bridge-email', '/bridge-age', '/bridge-age-branded'])
@pytest.mark.parametrize('entry', ['connectors', 'sandbox', None])
def test_demo_navigation_uses_entry_across_cards_and_forms(oidc_client, prefix, entry):
    app, _ = oidc_client
    suffix = '?entry=' + entry if entry else ''
    page = app.test_client().get(prefix + '/' + suffix, base_url='https://sandbox.example').text
    expected = entry or 'sandbox'
    assert ('Back to Wallet Connectors' in page) is (expected == 'connectors')
    assert ('Back to sandbox' in page) is (expected == 'sandbox')
    assert page.count('← Back to') == 1
    assert f'name="entry" value="{expected}"' in page
    if prefix == '/bridge':
        assert 'All Wallet demos' not in page
        assert 'action="/bridge-age/start"' in page
    else:
        assert f'href="/bridge/?entry={expected}"' in page
    if expected == 'connectors':
        assert 'href="http://192.168.0.65:5093/"' in page


@pytest.mark.parametrize('entry', ['connectors', 'sandbox'])
@pytest.mark.parametrize('outcome', ['success', 'cancelled', 'invalid_token'])
def test_navigation_snapshot_survives_callback_and_ignores_query_override(oidc_client, entry, outcome):
    app, context = oidc_client
    browser = app.test_client()
    page = browser.get('/bridge/?entry=' + entry, base_url='https://sandbox.example')
    token = re.search(r'name="csrf" value="([^\"]+)"', page.text).group(1)
    started = browser.post('/bridge/start', data={'csrf': token, 'entry': entry}, base_url='https://sandbox.example')
    values = parse_qs(urlsplit(started.location).query)
    assert values['redirect_uri'] == ['https://sandbox.example/bridge/callback']
    assert 'entry' not in values  # No new OIDC parameter or callback registration.
    context['nonce'] = values['nonce'][0]
    context['bad_signature'] = outcome == 'invalid_token'
    returned = 'error=access_denied' if outcome == 'cancelled' else 'code=test-code'
    opposite = 'sandbox' if entry == 'connectors' else 'connectors'
    result = browser.get('/bridge/callback?state=' + values['state'][0] + '&' + returned + '&entry=' + opposite,
                         base_url='https://sandbox.example')
    assert ('Back to Wallet Connectors' in result.text) is (entry == 'connectors')
    assert ('Back to sandbox' in result.text) is (entry == 'sandbox')
    assert f'href="/bridge/?entry={entry}"' in result.text
    assert result.status_code == (200 if outcome == 'success' else 400)


def test_popup_completion_and_stored_result_keep_navigation_origin(oidc_client):
    app, context = oidc_client
    context['age_claims'] = True
    browser = app.test_client()
    page = browser.get('/bridge-age-branded/?entry=connectors', base_url='https://sandbox.example')
    token = re.search(r'name="csrf" value="([^\"]+)"', page.text).group(1)
    started = browser.post('/bridge-age-branded/start', data={'csrf': token, 'entry': 'connectors',
        'mode': 'popup', 'flow': 'a'*32}, base_url='https://sandbox.example')
    values = parse_qs(urlsplit(started.location).query)
    context['nonce'] = values['nonce'][0]
    result = browser.get('/bridge-age-branded/callback?state=' + values['state'][0] + '&code=test-code', base_url='https://sandbox.example')
    assert 'Back to Wallet Connectors' in result.text and 'Back to sandbox' not in result.text
    identifier = re.search(r'data-result="([^\"]+)"', result.text).group(1)
    stored = browser.get('/bridge-age-branded/result/' + identifier + '?entry=sandbox', base_url='https://sandbox.example')
    assert 'Age eligibility confirmed' in stored.text and 'Back to Wallet Connectors' in stored.text
    assert 'Back to sandbox' not in stored.text
    assert 'href="/bridge-age-branded/?entry=connectors"' in stored.text


@pytest.mark.parametrize('query', ['entry=https://evil.example', 'entry=connectors&entry=sandbox',
    'entry=bad&return_to=https://evil.example'])
def test_navigation_rejects_arbitrary_or_ambiguous_destinations(oidc_client, query):
    app, _ = oidc_client
    page = app.test_client().get('/bridge/?' + query, base_url='https://sandbox.example').text
    assert 'Back to Wallet Connectors' not in page and 'Back to sandbox' in page
    assert page.count('← Back to') == 1
    assert 'evil.example' not in page
    assert 'name="entry" value="sandbox"' in page


def test_aws_navigation_uses_public_connectors_domain(tmp_path):
    settings = SandboxSettings(target='aws', hub_api_base_url='https://unused.example', api_key='', secrets_path=tmp_path/'missing')
    app = Flask(__name__)
    app.register_blueprint(create_bridge_blueprint(settings), url_prefix='/bridge')
    page = app.test_client().get('/bridge/?entry=connectors').text
    assert 'href="https://wallet-connectors.com/"' in page
    assert '192.168' not in page and '127.0.0.1' not in page


def test_two_tabs_keep_their_own_entry_after_callback(oidc_client):
    app, context = oidc_client
    browser = app.test_client()
    pending = []
    for entry in ['connectors', 'sandbox']:
        page = browser.get('/bridge/?entry=' + entry, base_url='https://sandbox.example')
        csrf = re.search(r'name="csrf" value="([^\"]+)"', page.text).group(1)
        response = browser.post('/bridge/start', data={'csrf': csrf, 'entry': entry}, base_url='https://sandbox.example')
        values = parse_qs(urlsplit(response.location).query)
        pending.append((entry, values))
    for entry, values in pending:
        context['nonce'] = values['nonce'][0]
        page = browser.get('/bridge/callback?state=' + values['state'][0] + '&code=test-code', base_url='https://sandbox.example')
        assert page.status_code == 200
        assert ('Back to Wallet Connectors' in page.text) is (entry == 'connectors')
        assert ('Back to sandbox' in page.text) is (entry == 'sandbox')


def test_pseudonymous_sandbox_requests_only_openid_and_checks_subject_only(oidc_client):
    app, context = oidc_client
    client, callback = start(app, context, 'pseudonymous')
    result = client.get(callback, base_url='https://sandbox.example')
    assert result.status_code == 200
    assert b'Pseudonymous authentication validated' in result.data
    assert b'Subject (sub)' in result.data
    assert b'pairwise-test-sub' in result.data
    for secret in ['Jane', 'test-access-token-only']:
        assert secret not in result.text
    assert 'sandbox_oidc_pseudonymous' in result.headers.get('Set-Cookie', '') or client.get_cookie('__Host-sandbox_oidc_pseudonymous', domain='sandbox.example')
    trace_url = re.search(r'href="([^\"]+/trace/[^\"]+)"', result.text).group(1)
    assert b'pairwise-test-sub' not in client.get(trace_url, base_url='https://sandbox.example').data
    assert client.get(callback, base_url='https://sandbox.example').status_code == 400


@pytest.mark.parametrize('surface,extra', [
    ('extra_id_claims', {'given_name': 'DO-NOT-DISPLAY'}),
    ('extra_id_claims', {'custom_user_attribute': 'DO-NOT-DISPLAY'}),
    ('extra_userinfo', {'email': 'DO-NOT-DISPLAY@example.org'}),
    ('extra_userinfo', {'age_over_18': True}),
])
def test_pseudonymous_sandbox_rejects_extra_attributes_instead_of_hiding_them(oidc_client, surface, extra):
    app, context = oidc_client
    context[surface] = extra
    client, callback = start(app, context, 'pseudonymous')
    response = client.get(callback, base_url='https://sandbox.example')
    assert response.status_code == 400
    assert b'Pseudonymous authentication validated' not in response.data
    assert b'DO-NOT-DISPLAY' not in response.data
    trace_url = re.search(r'href="([^\"]+/trace/[^\"]+)"', response.text).group(1)
    trace = client.get(trace_url, base_url='https://sandbox.example')
    assert b'DO-NOT-DISPLAY' not in trace.data
    assert b'pseudonymous_claims' in trace.data


@pytest.mark.parametrize('failure', ['bad_signature', 'wrong_sub'])
def test_pseudonymous_sandbox_keeps_signature_and_subject_checks(oidc_client, failure):
    app, context = oidc_client
    context[failure] = True
    client, callback = start(app, context, 'pseudonymous')
    assert client.get(callback, base_url='https://sandbox.example').status_code == 400


def test_pseudonymous_scope_and_state_are_independent_of_identity_demo(oidc_client):
    app, context = oidc_client
    browser = app.test_client()
    page = browser.get('/bridge-pseudonymous/', base_url='https://sandbox.example')
    csrf = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    started = browser.post('/bridge-pseudonymous/start', base_url='https://sandbox.example',
                           data={'csrf': csrf, 'scope': 'openid profile email'})
    values = parse_qs(urlsplit(started.location).query)
    assert values['scope'] == ['openid']
    assert values['redirect_uri'] == ['https://sandbox.example/bridge-pseudonymous/callback']
    assert browser.get('/bridge/callback?state='+values['state'][0]+'&code=test-code', base_url='https://sandbox.example').status_code == 400
    context.update(subject_only=True, nonce=values['nonce'][0])
    assert browser.get('/bridge-pseudonymous/callback?state='+values['state'][0]+'&code=test-code', base_url='https://sandbox.example').status_code == 200


def test_identity_sandbox_displays_all_received_oidc_attributes_without_technical_values(oidc_client):
    app, context = oidc_client
    context['identity_claims'] = {'birthdate': '1990-01-01', 'nationalities': ['FR', 'DE'],
                                'address': {'country_code': 'FR'}, 'pid_claims': {'extra': [1, 2]}}
    browser, callback = start(app, context)
    response = browser.get(callback, base_url='https://sandbox.example')
    assert response.status_code == 200
    for value in ['birthdate', '1990-01-01', 'nationalities', 'FR', 'DE', 'country_code', 'pid_claims', 'extra']:
        assert value in response.text
    for value in [context['nonce'], 'test-access-token-only']:
        assert value not in response.text
    trace_url = re.search(r'href="([^\"]+/trace/[^\"]+)"', response.text).group(1)
    trace = browser.get(trace_url, base_url='https://sandbox.example')
    for value in ['1990-01-01', 'pairwise-test-sub']:
        assert value not in trace.text


def sample_portrait(format='PNG'):
    from io import BytesIO
    from PIL import Image
    output = BytesIO()
    Image.new('RGB', (40, 60), (50, 90, 130)).save(output, format=format)
    return output.getvalue()


@pytest.mark.parametrize('format,wrapped', [('PNG', False), ('JPEG', True), ('JPEG2000', False)])
def test_identity_portrait_is_rendered_with_original_metadata(oidc_client, format, wrapped):
    from io import BytesIO
    from PIL import Image
    app, context = oidc_client
    raw = sample_portrait(format)
    value = base64.urlsafe_b64encode(raw).decode().rstrip('=')
    if wrapped:
        value = 'data:image/jpeg;base64,' + value
    context['identity_claims'] = {'portrait': value, 'pid_claims': {'picture': value}}
    browser, callback = start(app, context)
    response = browser.get(callback, base_url='https://sandbox.example')
    assert response.status_code == 200
    assert response.text.count('class="identity-portrait"') == 1
    assert f'Format: {format}' in response.text
    assert '40 × 60 pixels' in response.text
    assert f'Original image size: {len(raw)} bytes' in response.text
    assert 'width="40" height="60"' in response.text
    preview = re.search(r'<img src="data:image/[^;]+;base64,([^"]+)"', response.text).group(1)
    with Image.open(BytesIO(base64.b64decode(preview))) as image:
        assert image.size == (40, 60)
        assert image.format == ('PNG' if format == 'JPEG2000' else format)
    if format == 'JPEG2000':
        assert 'Browser preview converted to PNG.' in response.text
    assert value not in response.text.split('<details>')[1]  # No giant base64 in technical details.
    trace_url = re.search(r'href="([^"]+/trace/[^"]+)"', response.text).group(1)
    assert value not in browser.get(trace_url, base_url='https://sandbox.example').text


@pytest.mark.parametrize('value', ['https://example.com/photo.jpg', '<script>alert(1)</script>',
                                  'data:image/svg+xml;base64,PHN2Zy8+', 'not base64',
                                  base64.b64encode(b'not an image').decode()])
def test_invalid_portrait_does_not_break_valid_authentication_or_create_image(oidc_client, value):
    app, context = oidc_client
    context['identity_claims'] = {'portrait': value}
    browser, callback = start(app, context)
    response = browser.get(callback, base_url='https://sandbox.example')
    assert response.status_code == 200
    assert 'Identity verified' in response.text
    assert 'Image preview unavailable' in response.text
    assert '<img' not in response.text
    assert value not in response.text


def test_oversized_portrait_is_not_decoded():
    from test_bridge_app import present_identity_images
    info, claims, portraits = present_identity_images({'portrait': 'a' * 12_000_001}, {})
    assert 'oversized' in info['portrait']
    assert portraits == []


def test_image_dimension_limit():
    from io import BytesIO
    from PIL import Image
    from test_bridge_app import present_identity_images
    output = BytesIO()
    Image.new('1', (4001, 4000)).save(output, format='PNG')
    info, _, portraits = present_identity_images({'portrait': base64.b64encode(output.getvalue()).decode()}, {})
    assert 'unavailable' in info['portrait']
    assert portraits == []


def test_age_response_does_not_display_portrait(oidc_client):
    app, context = oidc_client
    context.update(age_claims=True, identity_claims={'portrait': base64.b64encode(sample_portrait()).decode()})
    browser = app.test_client()
    page = browser.get('/bridge-age/', base_url='https://sandbox.example')
    token = re.search(r'name="csrf" value="([^\"]+)"', page.text).group(1)
    started = browser.post('/bridge-age/start', data={'csrf': token}, base_url='https://sandbox.example')
    values = parse_qs(urlsplit(started.location).query)
    context['nonce'] = values['nonce'][0]
    response = browser.get('/bridge-age/callback?state=' + values['state'][0] + '&code=test-code',
                           base_url='https://sandbox.example')
    assert response.status_code == 200
    assert 'data:image' not in response.text
    assert 'Original image size' not in response.text


def test_age_popup_stored_result_does_not_expose_portrait(oidc_client):
    app, context = oidc_client
    context['age_claims'] = True
    context['identity_claims'] = {'portrait': base64.b64encode(sample_portrait()).decode()}
    browser = app.test_client()
    page = browser.get('/bridge-age-branded/', base_url='https://sandbox.example')
    token = re.search(r'name="csrf" value="([^"]+)"', page.text).group(1)
    started = browser.post('/bridge-age-branded/start', data={'csrf': token, 'mode': 'popup', 'flow': 'a'*32},
                           base_url='https://sandbox.example')
    values = parse_qs(urlsplit(started.location).query)
    context['nonce'] = values['nonce'][0]
    response = browser.get('/bridge-age-branded/callback?state=' + values['state'][0] + '&code=test-code',
                           base_url='https://sandbox.example')
    identifier = re.search(r'data-result="([^"]+)"', response.text).group(1)
    url = '/bridge-age-branded/result/' + identifier
    result = browser.get(url, base_url='https://sandbox.example')
    assert result.status_code == 200 and 'Age eligibility confirmed' in result.text
    assert 'data:image' not in result.text and 'Original image size' not in result.text
    assert app.test_client().get(url, base_url='https://sandbox.example').status_code == 404
