from sandbox_common import SandboxSettings


def test_explicit_hub_url_overrides_environment_and_default(monkeypatch, tmp_path):
    monkeypatch.setenv('MYENV', 'local')
    monkeypatch.setenv('HUB_API_BASE_URL', 'https://environment.example/')
    missing = tmp_path / 'absent.json'
    assert SandboxSettings.from_environment(secrets_path=missing).hub_api_base_url == 'https://environment.example'
    assert SandboxSettings.from_environment(secrets_path=missing, hub_api_base_url='https://explicit.example/').hub_api_base_url == 'https://explicit.example'
