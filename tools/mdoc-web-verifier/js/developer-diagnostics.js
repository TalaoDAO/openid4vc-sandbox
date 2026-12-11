/* Local developer diagnostics: transport metadata only, no protocol payloads. */
(function () {
    const entries = [];
    const start = performance.now();
    function record(event, fields = {}) {
        const entry = { time: new Date().toISOString(), elapsedMs: Math.round(performance.now() - start), event, ...fields };
        entries.push(entry);
        if (entries.length > 2000) entries.shift();
        const view = document.getElementById("devLog");
        if (view) {
            const row = document.createElement("div");
            row.className = "log-entry";
            row.textContent = JSON.stringify(entry);
            view.appendChild(row);
            while (view.children.length > 2000) view.firstChild.remove();
            view.scrollTop = view.scrollHeight;
        }
    }
    function failure(stage, error) {
        const hints = {
            NotFoundError: "No device selected, or the requested UUID/service is unavailable. Check the holder advertising and use a fresh QR.",
            SecurityError: "Check HTTPS/localhost, browser permission and a user-initiated Bluetooth action.",
            NetworkError: "Check holder range, advertising, Bluetooth state and GATT availability.",
            NotSupportedError: "Check the characteristic properties and platform Bluetooth support.",
        };
        record("error", { stage, name: error?.name || "Error", message: String(error?.message || error).slice(0, 300), hint: hints[error?.name] || "Check the last completed stage and the wallet-side log at the same timestamp." });
    }
    function download() {
        const text = "Web3 Digital Wallet — Reader developer diagnostics\nTransport metadata only; credential values and key material excluded.\n\n" + entries.map(e => JSON.stringify(e)).join("\n");
        const url = URL.createObjectURL(new Blob([text], { type: "text/plain;charset=utf-8" }));
        const link = document.createElement("a");
        link.href = url;
        link.download = `reader-log-${new Date().toISOString().replace(/[:.]/g, "-")}.txt`;
        link.click();
        setTimeout(() => URL.revokeObjectURL(url), 1000);
    }
    window.DevDiagnostics = { record, failure, download };
    document.getElementById("downloadDevLog")?.addEventListener("click", download);
    document.getElementById("clearDevLog")?.addEventListener("click", () => {
        entries.length = 0;
        document.getElementById("devLog").replaceChildren();
        record("log.cleared");
    });
    record("environment", { secureContext: window.isSecureContext, webBluetooth: !!navigator.bluetooth, browser: navigator.userAgent, platform: navigator.platform });
})();
