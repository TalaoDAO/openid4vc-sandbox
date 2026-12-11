import json
from types import SimpleNamespace
import pytest


@pytest.mark.parametrize('target,expected', [('local', 5077), ('aws', 5055)])
def test_simple_sandbox_launch_keeps_aws_port_and_uses_local_demo_callbacks(tmp_path, monkeypatch, target, expected):
    import sandbox
    path = tmp_path / 'private.json'
    path.write_text(json.dumps({'oidc_bridge_demos': {target: {'pid': {'redirect_uri': 'http://127.0.0.1:5077/bridge/callback'}}}}))
    settings = SimpleNamespace(target=target, api_key='test-key', secrets_path=path)
    calls = []
    fake = SimpleNamespace(config={'SANDBOX_SETTINGS': settings}, run=lambda **kwargs: calls.append(kwargs))
    monkeypatch.setattr(sandbox, 'app', fake)
    import sys
    monkeypatch.setattr(sys, 'argv', ['sandbox.py'])
    sandbox.main()
    assert calls[-1]['port'] == expected and calls[-1]['debug'] is False
    assert calls[-1]['use_reloader'] is (target == 'local')
