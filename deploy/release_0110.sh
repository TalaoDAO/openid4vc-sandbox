#!/usr/bin/env bash
# Run as admin after fetching and comparing the exact local release SHA.
set -euo pipefail
cd /opt/openid4vc-sandbox
target=${1:?expected full commit SHA}
previous=3d64cf91405f1e9a13e11bfe630bd8782341cfe9
baseline=9442feddf53c85c632406f1a0a6509b83e186be1
[[ $target =~ ^[0-9a-f]{40}$ && $(git branch --show-current) == main ]]
test "$(git rev-parse FETCH_HEAD)" = "$target"
test "$(git rev-parse "$target^")" = "$baseline"
test "$(git show "$target:VERSION")" = 0.1.10
current=$(git rev-parse HEAD)
case "$current" in
    "$previous"|"$baseline"|"$target") ;;
    *) echo 'STOP - unexpected sandbox revision' >&2; exit 1 ;;
esac
git status -sb
git diff --cached --quiet
saved=
if [[ $current == "$previous" && -n "$(git status --porcelain)" ]]; then
    # Accept only the exact 0.1.9 files already compared on both hosts.
    mapfile -t files < <(git diff --name-only "$previous" "$baseline")
    test "${#files[@]}" = 11
    diff -u <(printf '%s\n' "${files[@]}" | LC_ALL=C sort) \
        <(git status --porcelain --untracked-files=all | cut -c4- | LC_ALL=C sort)
    for file in "${files[@]}"; do
        test -f "$file" && test ! -L "$file" || exit 1
        git show "$baseline:$file" | cmp - "$file"
    done
    git stash push --include-untracked -m "Sandbox 0.1.9 before $target" -- "${files[@]}"
    saved=$(git rev-parse stash@{0})
    echo "Saved 0.1.9 in stash $saved (keep this backup)"
fi
test -z "$(git status --porcelain)"
if ! git pull --ff-only origin main; then
    if [[ -n $saved && $(git rev-parse HEAD) == "$previous" && -z $(git status --porcelain) ]]; then
        git stash apply "$saved"
    fi
    exit 1
fi
test "$(git rev-parse HEAD)" = "$target"
test -z "$(git status --porcelain)"
MYENV=aws .venv/bin/python -B -c 'from sandbox import create_sandbox_app; create_sandbox_app()'
sudo systemctl restart openid4vc-sandbox
systemctl is-active openid4vc-sandbox
.venv/bin/python -B - <<'PY'
import time
import requests

base = "https://sandbox.openid4vc-hub.com"
for attempt in range(15):
    try:
        health = requests.get(base + "/health", timeout=5).json()
        if health.get("target") == "aws" and health.get("status") == "ok":
            break
    except (requests.RequestException, ValueError):
        pass
    time.sleep(1)
else:
    raise SystemExit("STOP - sandbox health")
for path, status, marker in [
    ("/verifier/haip/11", 404, ""),
    ("/verifier/haip/12", 200, "france-identite-pid-mdoc"),
    ("/verifier/iso/1", 200, "ISO 18013-7"),
    ("/issuer/core/17", 200, "wallet-companion-declaration"),
]:
    r = requests.get(base + path, timeout=45, allow_redirects=False)
    print(path, r.status_code)
    if r.status_code != status or marker not in r.text:
        raise SystemExit("STOP - " + path)
PY
echo "Sandbox 0.1.10 OK $target"
