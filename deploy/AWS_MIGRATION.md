# AWS migration — operator procedure (not executed)

Target: /opt/openid4vc-sandbox. Existing service: openid4vc-sandbox.service,
admin:admin, MYENV=aws, 127.0.0.1:8002. Existing bridge-state.conf grants writes
to /opt/openid4vc-hub/sandbox_data and UMask=0077. Preserve that original drop-in.
Nginx routing, public domain, TLS and registered callbacks remain unchanged.

## Order and preparation

1. Create the dedicated GitHub repository, push the sandbox commit, then clone
   it into /opt/openid4vc-sandbox. Build its own .venv and install
   requirements-lock.txt. Review the exact sandbox commit before running it.
2. Do NOT pull the Hub extraction commit yet: it removes the sources currently
   used by the old sandbox service. First switch the sandbox to its new checkout.
3. Record the actual service and Nginx configuration. Keep a private backup of
   systemctl cat openid4vc-sandbox.service and its drop-in directory. No secrets
   or process environment should be published in Git or the report.
4. Copy the actual AWS /opt/openid4vc-hub/sandbox-secrets.json to the new checkout
   with owner admin:admin, mode 0600. Preserve every field and session secret.
   Compare the parsed documents or private file hashes. Never upload the local
   workstation's config over the AWS file. Never copy Hub secrets.json.
5. Verify the new checkout on a temporary loopback port (e.g. 18002), without
   creating Wallet sessions or initiating OIDC logins. Check /health, /issuer/,
   /verifier/, /reader/, /bridge/ and static assets. It must show the AWS target
   and production Hub URL. Do not use the temporary origin for registered callbacks.
   Stop the temporary process before migrating state.

## Switch

Allow pending Wallet journeys to finish, including the in-process deferred
workers (their pending work is lost on restart). During a short maintenance window:

```bash
sudo systemctl stop openid4vc-sandbox.service
```

Back up sandbox-secrets.json and sandbox_data privately, then copy all existing
sandbox-owned SQLite databases (including sidecar files if any) into the matching
relative paths under /opt/openid4vc-sandbox/sandbox_data. Copy state only while
both old and new sandbox processes are stopped. Preserve ownership, 0600 files
and 0700 private directories. Do not recursively chmod/chown the Hub checkout.
Do not copy state from the workstation. Check source/target inventory and hashes.

Install the reviewed drop-in from the new repository:

```bash
sudo install -d -m 755 /etc/systemd/system/openid4vc-sandbox.service.d
sudo install -m 644 /opt/openid4vc-sandbox/deploy/separate-directory.conf /etc/systemd/system/openid4vc-sandbox.service.d/separate-directory.conf
sudo systemctl daemon-reload
sudo systemctl start openid4vc-sandbox.service
sudo systemctl show openid4vc-sandbox.service -p ActiveState -p WorkingDirectory -p ExecStart -p ReadWritePaths
curl -fsS http://127.0.0.1:8002/health
```

The new drop-in resets ExecStart and ReadWritePaths after bridge-state.conf.
Keep User/Group=admin, MYENV=aws, UMask=0077, two workers and port 8002 unchanged.
Restart only the sandbox. No Hub/bridge restart, migration or Nginx change.

Verify the real public origin, all assets and five exact OIDC callbacks, then run
explicitly authorized issuance, verification and OIDC journeys. A health 200 is
not a complete Wallet test. Once accepted, the operator may pull the Hub cleanup
commit. Hub administrative helpers now keep their own fixed samples under
scripts/data; their sandbox config argument must use the new private path.

## Rollback

Before Hub cleanup, stop sandbox, preserve new state privately, remove only
separate-directory.conf, daemon-reload and start the previous service. Original
code/config/state remain in the Hub checkout. Do not overwrite active SQLite
files. After Hub cleanup, restore the previous reviewed Hub code first, or use
a retained sandbox release checkout; do not point a service at removed files.
Never roll back Hub's database for this extraction.
