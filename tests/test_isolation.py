"""Enforce the HTTP-only boundary between the standalone sandbox and Hub."""

import ast
import os
from pathlib import Path
import subprocess
import shutil
import sys


ROOT = Path(__file__).resolve().parents[1]
SANDBOX_ROOT = ROOT
SANDBOX_FILES = (
    "sandbox.py", "sandbox_common.py", "sandbox_deferred.py", "sandbox_images.py",
    "test_issuer_app.py", "test_verifier_app.py", "test_bridge_app.py",
)


def imports(path):
    for node in ast.walk(ast.parse(path.read_text())):
        if isinstance(node, ast.Import):
            yield from (alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            yield node.module


def test_sandbox_has_no_hub_or_test_fixture_imports():
    for name in SANDBOX_FILES:
        assert not [module for module in imports(SANDBOX_ROOT / name)
                    if module.split(".")[0] in {"app", "main", "wsgi", "tests", "scripts"}], name


def test_sandbox_runs_as_an_external_client_without_hub_source(tmp_path):
    for name in SANDBOX_FILES:
        shutil.copyfile(SANDBOX_ROOT / name, tmp_path / name)
    shutil.copytree(SANDBOX_ROOT / "sandbox_data", tmp_path / "sandbox_data")
    shutil.copytree(SANDBOX_ROOT / "tools/mdoc-web-verifier", tmp_path / "tools/mdoc-web-verifier")
    subprocess.run([
        sys.executable, "-c", """
import importlib.util
import sys
from pathlib import Path
from types import SimpleNamespace
assert importlib.util.find_spec('app') is None
from sandbox import create_sandbox_app
from sandbox_common import SandboxSettings
import test_issuer_app
app = create_sandbox_app(SandboxSettings(target='local', hub_api_base_url='https://external-hub.example', api_key='test-client-key'))
assert not any(name == 'app' or name.startswith('app.') for name in sys.modules)
assert Path(app.static_folder).resolve() == Path('sandbox_data/static').resolve()
client = app.test_client()
assert client.get('/').status_code == 200
assert client.get('/reader/').status_code == 200
assert client.get('/static/img/talao-icon.png').status_code == 200
assert client.get('/static/uploads/credential-assets/missing.png').status_code == 404
calls = []
def external_api(url, **kwargs):
    calls.append((url, kwargs))
    return SimpleNamespace(status_code=201, json=lambda: {
        'issuance_id': 'external-session',
        'qr_code_content': 'openid-credential-offer://test',
    })
test_issuer_app.requests.post = external_api
result = client.post('/issuer/start', data={'issuer': 'core-por-issuer'})
assert result.status_code == 200
assert calls[0][0] == 'https://external-hub.example/api/v1/issuances'
assert calls[0][1]['headers']['X-API-Key'] == 'test-client-key'
assert b'test-client-key' not in result.data
""",
    ], cwd=tmp_path, check=True, capture_output=True, text=True)
