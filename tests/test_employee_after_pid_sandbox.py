import copy
import json
import re
from types import SimpleNamespace

import pytest

import test_issuer_app as sandbox
from tests.test_issuer_test_app import TEST_SETTINGS

SELECTION = 'haip-employee-issuer:employee-after-pid'


def scenario():
    return next(item for item in sandbox.ISSUERS if item['selection_id'] == SELECTION)


def verified_issuance():
    return {
        'issuance_id': 'employee-pid-session',
        'status': 'pending', 'expires_at': '2099-01-01T00:00:00Z',
        'credentials': [{'item_id': 42, 'credential_configuration_id': 'employee_mdoc', 'status': 'pending'}],
        'authorization': {'mode': 'openid4vp', 'status': 'awaiting_application',
            'verifier': 'haip-verifier-2', 'presentation_configuration_id': 'pid-mdoc',
            'presentation': {'presentation_id': 'linked-pid-session', 'status': 'completed',
                'verification': {'dcql': 'valid', 'holder_binding': 'valid', 'warnings': []},
                'credentials': {'pid': [{'format': 'mso_mdoc', 'doctype': 'eu.europa.ec.eudi.pid.1',
                    'claims': {'eu.europa.ec.eudi.pid.1': {'given_name': 'Alice', 'family_name': 'Martin',
                        'birth_date': '1990-01-01', 'portrait': 'do-not-copy'}},
                    'verification': {'issuer_signature': 'valid', 'holder_binding': 'valid',
                        'issuer_trust': 'x509_trust_anchor', 'warnings': []}}]}}},
    }


def test_card_is_appended_and_existing_employee_tests_are_unchanged(monkeypatch):
    def unavailable(*args, **kwargs):
        raise sandbox.requests.RequestException('metadata unavailable')
    monkeypatch.setattr(sandbox.requests, 'get', unavailable)
    haip = [item for item in sandbox.ISSUERS if item['profile'] == 'haip']
    assert haip[10]['selection_id'] == 'haip-employee-issuer:pre-authorized'
    assert haip[11]['selection_id'] == 'haip-employee-issuer:auth-code'
    assert haip[14]['selection_id'] == SELECTION
    client = sandbox.create_issuer_app(TEST_SETTINGS).test_client()
    page = client.get('/haip/15')
    assert page.status_code == 200
    assert b'Employee Badge after PID verification' in page.data
    assert SELECTION.encode() in page.data


@pytest.mark.parametrize('issuer_present', [False, True])
@pytest.mark.parametrize('group_id', ['pid', 'pid_mdoc'])
def test_http_create_poll_finalize_across_workers(monkeypatch, issuer_present, group_id):
    posted = []
    verified = verified_issuance()
    groups = verified['authorization']['presentation']['credentials']
    groups[group_id] = groups.pop('pid')
    if issuer_present:
        verified['issuer'] = 'haip-employee-issuer'
    def post(url, **kwargs):
        assert kwargs['headers']['X-API-Key'] == TEST_SETTINGS.api_key
        posted.append((url, kwargs['json']))
        if url.endswith('/api/v1/issuances'):
            return SimpleNamespace(status_code=201, json=lambda: {
                'issuance_id': verified['issuance_id'], 'qr_code_content': 'openid-credential-offer://test'})
        assert url.endswith('/employee-pid-session/authorization/finalize')
        return SimpleNamespace(status_code=200, json=lambda: {**verified, 'authorization': {
            **verified['authorization'], 'status': 'ready_for_authorization'}})
    def get(url, **kwargs):
        assert url.endswith('/api/v1/issuances/employee-pid-session')
        assert kwargs['headers']['X-API-Key'] == TEST_SETTINGS.api_key
        return SimpleNamespace(status_code=200, json=lambda: verified)
    monkeypatch.setattr(sandbox.requests, 'post', post)
    monkeypatch.setattr(sandbox.requests, 'get', get)
    browser = sandbox.create_issuer_app(TEST_SETTINGS).test_client()
    started = browser.post('/start', data={'issuer': SELECTION})
    assert started.status_code == 200
    assert posted[0][1] == {
        'issuer': 'haip-employee-issuer', 'grant_type': 'authorization_code',
        'initiation_mode': 'issuer_initiated', 'expires_in': TEST_SETTINGS.session_expires_in,
        'authorization': {'mode': 'openid4vp', 'verifier': 'haip-verifier-2',
                          'presentation_configuration_id': 'pid-mdoc'},
        'credentials': [{'credential_configuration_id': 'employee_mdoc'}]}
    assert b'employment details are fictitious' in started.data
    assert TEST_SETTINGS.api_key.encode() not in started.data
    status_url = json.loads(re.search(r'const statusUrl = ("[^"]+");', started.text).group(1))
    other_worker = sandbox.create_issuer_app(TEST_SETTINGS).test_client()
    assert other_worker.get(status_url+'x').status_code == 400
    result = other_worker.get(status_url)
    assert result.status_code == 200
    assert result.json['authorization']['status'] == 'ready_for_authorization'
    claims = posted[-1][1]['credentials'][0]['claims']
    assert claims['given_name'] == 'Alice' and claims['family_name'] == 'Martin'
    assert claims['employee_id'] == sandbox.EMPLOYEE_MDOC_CLAIMS['employee_id']
    assert 'portrait' not in claims and 'birth_date' not in claims and 'email' not in claims
    assert posted[-1][1]['outcome'] == 'ready'
    assert posted[-1][1]['credentials'][0]['item_id'] == 42
    assert 'given_name' not in scenario()['application_finalization']['credentials'][0]['claims']


@pytest.mark.parametrize('bad', ['summary_dcql', 'summary_binding', 'summary_warning',
    'signature', 'binding', 'trust', 'credential_warning', 'missing_name', 'empty_name',
    'multiple_pid', 'multiple_groups', 'unknown_group', 'wrong_doctype', 'wrong_format', 'wrong_namespace', 'no_credentials'])
def test_pid_policy_failure_rejects_badge(bad):
    issuance = verified_issuance()
    presentation = issuance['authorization']['presentation']
    credential = presentation['credentials']['pid'][0]
    if bad == 'summary_dcql': presentation['verification']['dcql'] = 'invalid'
    elif bad == 'summary_binding': presentation['verification']['holder_binding'] = 'invalid'
    elif bad == 'summary_warning': presentation['verification']['warnings'] = ['warning']
    elif bad == 'signature': credential['verification']['issuer_signature'] = 'invalid'
    elif bad == 'binding': credential['verification']['holder_binding'] = 'invalid'
    elif bad == 'trust': credential['verification']['issuer_trust'] = 'unanchored_test_mode'
    elif bad == 'credential_warning': credential['verification']['warnings'] = ['warning']
    elif bad == 'missing_name': del credential['claims']['eu.europa.ec.eudi.pid.1']['given_name']
    elif bad == 'empty_name': credential['claims']['eu.europa.ec.eudi.pid.1']['family_name'] = ' '
    elif bad == 'multiple_pid': presentation['credentials']['pid'].append(copy.deepcopy(credential))
    elif bad == 'multiple_groups': presentation['credentials']['pid_mdoc'] = [copy.deepcopy(credential)]
    elif bad == 'unknown_group': presentation['credentials'] = {'other': [credential]}
    elif bad == 'wrong_doctype': credential['doctype'] = 'other'
    elif bad == 'wrong_format': credential['format'] = 'dc+sd-jwt'
    elif bad == 'wrong_namespace': credential['claims'] = {'other': {'given_name': 'Alice'}}
    elif bad == 'no_credentials': presentation['credentials'] = {}
    assert sandbox._application_finalization_payload(scenario(), issuance) == {'outcome': 'rejected'}


@pytest.mark.parametrize('bad', ['issuer', 'verifier', 'configuration', 'mode', 'item'])
def test_mismatched_hub_response_never_finalizes_another_scenario(bad):
    issuance = verified_issuance()
    if bad == 'issuer': issuance['issuer'] = 'other'
    elif bad == 'verifier': issuance['authorization']['verifier'] = 'other'
    elif bad == 'configuration': issuance['authorization']['presentation_configuration_id'] = 'other'
    elif bad == 'mode': issuance['authorization']['mode'] = 'test_direct'
    elif bad == 'item': issuance['credentials'][0]['credential_configuration_id'] = 'other'
    with pytest.raises(RuntimeError):
        sandbox._application_finalization_payload(scenario(), issuance)


@pytest.mark.parametrize('state', ['presentation_pending', 'ready_for_authorization', 'authorized', 'rejected'])
def test_waiting_or_finalized_sessions_do_not_trigger_finalization(state):
    issuance = verified_issuance()
    issuance['authorization']['status'] = state
    assert sandbox._application_finalization_payload(scenario(), issuance) is None


def test_employee_flag_is_scoped_to_the_supported_scenario():
    invalid = copy.deepcopy(scenario())
    invalid['authorization'] = {'mode': 'test_consent'}
    with pytest.raises(RuntimeError):
        sandbox._validated_issuers((invalid,))


def test_issuer_initiated_polling_does_not_require_wallet_only_issuer_field():
    # API.md and _issuance_session_json expose issuer only for wallet-initiated
    # sessions. An issuer-initiated offer is bound by its signed sandbox context.
    issuance = verified_issuance()
    issuance.pop('issuer', None)
    result = sandbox._application_finalization_payload(scenario(), issuance)
    assert result['outcome'] == 'ready'
    assert result['credentials'][0]['claims']['given_name'] == 'Alice'
