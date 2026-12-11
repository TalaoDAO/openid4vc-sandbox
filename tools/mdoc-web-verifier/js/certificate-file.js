/* Local certificate import; no network requests. */
(function () {
    async function read(file) {
        if (!file || !file.size || file.size > 262144)
            throw new Error("Choose a non-empty certificate file of at most 256 KB.");
        let bytes = new Uint8Array(await file.arrayBuffer());
        const text = new TextDecoder().decode(bytes).trim();
        if (text.includes("-----BEGIN")) {
            const match = text.match(/^-----BEGIN CERTIFICATE-----\s*([A-Za-z0-9+/=\s]+)\s*-----END CERTIFICATE-----$/);
            if (!match) throw new Error("Choose one public certificate, without private keys or a certificate bundle.");
            const body = match[1].replace(/\s/g, "");
            try { bytes = Uint8Array.from(atob(body), c => c.charCodeAt(0)); }
            catch { throw new Error("Invalid PEM encoding."); }
        }
        if (bytes[0] !== 0x30) throw new Error("Expected an X.509 certificate in PEM or DER format.");
        let binary = "";
        for (const byte of bytes) binary += String.fromCharCode(byte);
        const lines = btoa(binary).match(/.{1,64}/g).join("\n");
        return { bytes, pem: `-----BEGIN CERTIFICATE-----\n${lines}\n-----END CERTIFICATE-----\n` };
    }
    window.CertificateFile = { read };
})();
