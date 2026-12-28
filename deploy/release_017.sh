#!/usr/bin/env bash
# Run as admin. Only the dedicated Sandbox checkout and service are updated.
set -euo pipefail
cd /opt/openid4vc-sandbox
target=${1:?missing commit}
[[ $target =~ ^[0-9a-f]{40}$ && $(git branch --show-current) == main ]]
test "$(git rev-parse FETCH_HEAD)" = "$target"
if [[ ${2:-origin} == bundle ]]; then
    # Operator transferred one reviewed commit over SSH. Do not move origin/main.
    test "$(git rev-parse origin/main)" = e1f2c877d3f7ef17d86c91ef7bd103efe577e2a0
    test "$(git show -s --format=%P "$target")" = "$(git rev-parse origin/main)"
else
    test "$(git rev-parse origin/main)" = "$target"
fi
test "$(git show "$target:VERSION")" = 0.1.7
previous=$(git rev-parse HEAD)
case "$previous" in
  9667ef8af06fd13a88b44091128d2c8e60ae2f73|e1f2c877d3f7ef17d86c91ef7bd103efe577e2a0|"$target") ;;
  *) echo "STOP - unexpected Sandbox revision"; exit 1 ;;
esac
git diff --quiet
git diff --cached --quiet
git merge-base --is-ancestor HEAD "$target"
echo "Previous sandbox $previous"

# Hub 1.10.126 checks permission before rejecting an empty batch, before admission.
MYENV=aws .venv/bin/python -B - "$target" <<'PY'
import json
import subprocess
import sys
import requests
from sandbox_common import SandboxSettings, api_headers

base = "https://openid4vc-hub.com"
settings = SandboxSettings.from_environment(hub_api_base_url=base)
cases = json.loads(subprocess.check_output(["git", "show", sys.argv[1] + ":sandbox_data/companion-issuers.json"]))
if sorted(item["number"] for item in cases.values()) != list(range(18, 26)):
    raise SystemExit("STOP - unexpected issuer list")
denied = []
with requests.Session() as http:
    http.trust_env = False
    for kind, item in cases.items():
        slug = item["slug"]
        response = http.post(base + "/api/v1/issuances", headers=api_headers(settings),
                             json={"issuer": slug, "credentials": [], "expires_in": -1},
                             timeout=10, allow_redirects=False)
        if response.status_code != 400 or response.json().get("error") != "credentials must be a non-empty array":
            denied.append((slug, response.status_code))
        else:
            print(slug, "access OK")
if denied:
    raise SystemExit(f"STOP - verify Sandbox permissions {denied}")
PY

if [[ $previous != "$target" ]]; then
    git merge --ff-only "$target"
    test "$(git rev-parse HEAD)" = "$target"
    MYENV=aws .venv/bin/python -B -c 'from sandbox import create_sandbox_app; create_sandbox_app()' # startup check
    sudo systemctl restart openid4vc-sandbox.service
fi
sudo systemctl is-active openid4vc-sandbox.service
.venv/bin/python -B - <<'PY'
import json
import time
from pathlib import Path
import requests

base = "http://127.0.0.1:8002"
for attempt in range(25):
    try:
        health = requests.get(base + "/health", timeout=3).json()
        if (health.get("status") == "ok" and health.get("target") == "aws"
                and health.get("hub_api_base_url") == "https://openid4vc-hub.com"):
            break
    except (requests.RequestException, ValueError):
        pass
    time.sleep(1)
else:
    raise SystemExit("STOP - sandbox health")

def check(path, status, *markers):
    page = requests.get(base + path, timeout=90, allow_redirects=False)
    if page.status_code != status or any(m not in page.text for m in markers):
        raise SystemExit("STOP - " + path)
    return page.text

menu = check("/issuer/", 200, 'data-profile="core"', "/issuer/core/17")
if "santa_claus_assistant_sd_jwt" in menu or "/issuer/core/16" in menu:
    raise SystemExit("STOP - Santa remains visible")
check("/issuer/core/16", 404)
check("/issuer/haip/21", 404)
check("/issuer/core/17", 200, "wallet-companion-declaration", "personal_declaration_sd_jwt")
check("/verifier/haip/11", 200, "wallet-companion-personal-statement")
for area, count in (("issuer", 7), ("verifier", 4)):
    for number in range(1, count + 1):
        check(f"/{area}/eudi_wallet/{number}", 404)
for kind, case in json.loads(Path("sandbox_data/companion-issuers.json").read_text()).items():
    path = "/issuer/core/" + str(case["number"])
    if path not in menu:
        raise SystemExit("STOP - missing menu entry " + path)
    check(path, 200, case["slug"], "personal_declaration_sd_jwt",
          f"complice-{kind}-v1.webp", "complice-v1.png", *case["titles"].values())
    print(path, "OK")
PY
echo "Sandbox 0.1.7 OK $target"
