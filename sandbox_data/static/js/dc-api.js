"use strict";

function setupDigitalPresentation(url, csrf, token, expires, poll) {
  const button = document.getElementById("dc-open");
  const message = document.getElementById("message");
  const status = document.getElementById("status");
  const digital = JSON.parse(document.getElementById("dc-options").textContent);
  const protocols = digital.requests.map(entry => entry.protocol);
  const unavailable = text => {
    status.textContent = "Wallet unavailable";
    message.textContent = text;
    button.disabled = true;
  };
  if (!window.isSecureContext || !window.DigitalCredential || !navigator.credentials?.get ||
      !protocols.some(protocol => window.DigitalCredential.userAgentAllowsProtocol?.(protocol) !== false)) {
    unavailable("This browser does not support the requested protocols here. Try a QR code or Wallet link.");
    return;
  }
  const deadline = Date.parse(expires);
  button.onclick = async () => {
    if (button.disabled) return;
    if (!(Date.now() < deadline)) {
      unavailable("The request expired. Start a new test.");
      return;
    }
    button.disabled = true;
    let credential;
    try {
      credential = await navigator.credentials.get({ mediation: "required", digital });
    } catch {
      status.textContent = "Presentation interrupted";
      message.textContent = "The request was cancelled or no compatible Wallet was available.";
      button.disabled = false;
      return;
    }
    let data = credential?.data;
    if (typeof data === "string") {
      try { data = JSON.parse(data); } catch { data = null; }
    }
    if (!protocols.includes(credential?.protocol) || !data || Object.keys(data).length !== 1 ||
        !(typeof data.response === "string" || typeof data.error === "string")) {
      unavailable("Unexpected Wallet response. Start a new test.");
      return;
    }
    const selected = document.getElementById("dc-selected");
    if (selected) {
      selected.textContent = "Wallet protocol: " + credential.protocol;
      selected.hidden = false;
    }
    status.textContent = "Checking the presentation…";
    try {
      const result = await fetch(url, {
        method: "POST",
        headers: {"Content-Type": "application/json", "X-CSRF-Token": csrf, "X-DC-Session": token},
        body: JSON.stringify(data)
      });
      if (!result.ok) message.textContent = "Submission failed. Checking the session status.";
    } catch {
      message.textContent = "Connection lost. Checking the session without resubmitting.";
    }
    document.getElementById("dc-fallback").hidden = true;
    await poll();
  };
}
