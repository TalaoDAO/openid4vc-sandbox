#!/usr/bin/env bash
set -euo pipefail
cd /opt/openid4vc-sandbox
target=${1:?missing commit}
[[ $target =~ ^[0-9a-f]{40}$ && $(git branch --show-current) == main ]]
test "$(git rev-parse FETCH_HEAD)" = "$target"
test "$(git show "$target:VERSION")" = 0.1.6
test "$(git rev-parse HEAD)" = 9667ef8af06fd13a88b44091128d2c8e60ae2f73
git diff --quiet
git diff --cached --quiet
git merge-base --is-ancestor HEAD "$target"
echo "Previous sandbox $(git rev-parse HEAD)"
git show "$target:deploy/check_statement_access.py" | MYENV=aws .venv/bin/python -B -
git merge --ff-only "$target"
test "$(git rev-parse HEAD)" = "$target"
.venv/bin/python -m py_compile sandbox.py sandbox_common.py test_issuer_app.py test_verifier_app.py
sudo systemctl restart openid4vc-sandbox.service
sudo systemctl is-active openid4vc-sandbox.service
.venv/bin/python - <<'PY'
import time
import requests

base = "http://127.0.0.1:8002"
for attempt in range(20):
    try:
        health = requests.get(base + "/health", timeout=3).json()
        if health.get("status") == "ok" and health.get("target") == "aws":
            break
    except (requests.RequestException, ValueError):
        pass
    time.sleep(1)
else:
    raise SystemExit("STOP - sandbox health")
for path, marker in (
    ("issuer/core/16", "santa_claus_assistant_sd_jwt"),
    ("issuer/core/17", "personal_declaration_sd_jwt"),
    ("verifier/haip/10", "bcdiploma-enrollment-sd-jwt"),
    ("verifier/haip/11", "wallet-companion-personal-statement"),
    ("static/js/companion-statement.js", "showStatement"),
):
    page = requests.get(base + "/" + path, timeout=30, allow_redirects=False)
    if page.status_code != 200 or marker not in page.text:
        raise SystemExit("STOP - " + path)
    print(path, "OK")
for area, count in (("issuer", 7), ("verifier", 4)):
    root = base + "/" + area + "/"
    page = requests.get(root, timeout=90, allow_redirects=False)
    if page.status_code != 200 or 'data-profile="eudi_wallet"' in page.text or 'data-profile="core"' not in page.text:
        raise SystemExit("STOP - menu " + area)
    for n in range(1, count + 1):
        path = f"eudi_wallet/{n}"
        if requests.get(root + path, timeout=8, allow_redirects=False).status_code != 404:
            raise SystemExit("STOP - " + area + "/" + path)
    print(area, "OK", count, "retired URLs verified")
PY
echo "Sandbox 0.1.6 OK $target"
