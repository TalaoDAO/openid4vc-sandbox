# Local mdoc reader

The unified sandbox also serves this reader at http://127.0.0.1:5055/reader/,
accessible through its third home-page choice, Reader. Restart the sandbox
after changing sandbox.py. No second server is required in this mode.

From the openid4vc-hub directory:

```bash
python3 ready.py
```

Open http://localhost:8765/ in Chrome or Edge. Bluetooth must be available
on the computer. Use a fresh wallet engagement QR, select the requested
credentials, and authorize the Bluetooth device in the browser dialog.
Stop the server with Ctrl+C. Use `--port 8766` to change the port or `--open`
to open the default browser. No Python dependencies are required.

The server binds only to loopback and serves only this static directory,
not the Hub or its configuration files. It does not require Flask, PostgreSQL
or Redis. HTTP localhost is a browser secure context; accessing a LAN IP over
plain HTTP does not provide the same Web Bluetooth support.

Source: https://github.com/stelauconseil/mdoc-web-verifier
Upstream snapshot: 4554cdd7597f6782966f5b2aa442ee93a317f6b5 (2026-10-14 download).
This is the public upstream source, not an exact snapshot of the France
Identite deployment. Upstream LICENSE and NOTICE are retained.

Local modification in js/device-engagement.js: parse the DeviceRetrievalMethods
and select only a BLE version-1 method advertising holder peripheral/server
support (option 0 is true), using its option-10 16-byte UUID. Option 11 is
never used for Web Bluetooth. Central-only wallets produce a clear error.
The original DeviceEngagement bytes remain unchanged for session cryptography.

Run the regression checks with Node.js:

```bash
node tools/mdoc-web-verifier/test-ble-selection.cjs
node tools/mdoc-web-verifier/test-developer-log.cjs
node tools/mdoc-web-verifier/test-claim-selection.cjs
```

These checks cover parsing and UUID selection; a live wallet/BLE exchange
still needs physical hardware. Issuer verification requires appropriate IACA
certificates. This local copy preserves upstream certificate handling and
optional remote VICAL imports; it does not ship additional trust anchors.

The interface uses the Web3 Digital Wallet sandbox branding and layout.
Upstream copyright notices, LICENSE and NOTICE remain in the source bundle.
All expandable sections, including the Developer log, are closed on initial load. The log exports transport diagnostics
as a timestamped text file. It records browser capabilities, advertised BLE
roles/UUIDs, selected service, GATT attempts and characteristic properties,
fragment sizes, transfer durations, decryption and verification outcomes.
The export excludes raw protocol payloads and private keys. Application
activity and the existing optional verbose console remain separate from this
diagnostic export. Logs stay in browser memory (last 2000 entries).
IACA certificates are imported from a local PEM or DER file (256 KB maximum),
one certificate per file, through the browser file picker. They remain in the
existing browser-local trust store; the file is not uploaded to the server.
Disconnect appears next to Connected and terminates the BLE session; remote
disconnects also reset the connection UI.
The Camera selector lists video inputs and permits switching during scanning.
Device labels may only appear after camera permission is granted. QR detection
prepares and focuses the connection button; the Bluetooth chooser still needs
a user click, as required by Web Bluetooth.
EU PID, Photo ID, mDL, EU Age Verification and Employee Badge expose individual claim checkboxes, initially all
unchecked. Field choices reuse the existing preset catalogue and are not a
claim of exhaustive profile coverage. Photo ID keeps its three namespaces.
Each document has an explicit checkbox, initially unchecked. Claim controls
are enabled only for checked documents. Unchecked documents are omitted even
if earlier claim choices remain checked. A selected document with no claims
blocks the request with a clear message. Only selected claims are requested,
with intentToRetain false. BIDA is removed from the Reader menu.
Employee Badge is a local demo preset with doctype and namespace
`com.openid4vc-hub.employee.1`, matching the Hub's Employee mdoc catalogue:
identity, employee identifier, email, job/department, employer identifiers,
employment dates, issuing authority and optional binary JPEG portrait. The
portrait claim is initially unchecked, like the other fields. It uses the common request builder and
verification path, with no automatic IACA import or Reader Authentication key
selection. The certificate trust store remains browser-local. Hardware QR/BLE
interoperability must be tested separately from CBOR request-generation tests.
