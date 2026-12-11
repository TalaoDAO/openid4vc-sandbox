/*
  Copyright (c) 2026 Stelau
  Author: Nicolas Chalanset

  Device Engagement module
  Parses mdoc URI, extracts DeviceEngagement, BLE options, and wallet eSenderKey
*/

(function () {
    function getCBOR() {
        return window.CBOR || self.CBOR || self.cbor;
    }

    function b64ToBytesBrowserSafe(b64) {
        b64 = b64.replace(/\s+/g, "").replace(/[^A-Za-z0-9+/=]/g, "");
        const pad = b64.length % 4 === 0 ? 0 : 4 - (b64.length % 4);
        b64 += "=".repeat(pad);
        const raw = atob(b64);
        const out = new Uint8Array(raw.length);
        for (let i = 0; i < raw.length; i++) out[i] = raw.charCodeAt(i);
        return out;
    }
    // Some keyboard-wedge laser scanners substitute base64url characters.
    // Normalize common artifacts to valid base64url before decoding.
    function normalizeScannerArtifacts(s) {
        return (
            s
                // Known substitutions observed: '!' -> '_' and '§' -> '-'
                .replace(/!/g, "_")
                .replace(/§/g, "-")
                // Normalize various dash characters to simple hyphen-minus
                .replace(
                    /[–—−\u2010\u2011\u2012\u2013\u2014\u2212\uFF0D]/g,
                    "-",
                )
                // Normalize fullwidth underscore if ever present
                .replace(/[\uFF3F]/g, "_")
        );
    }
    function b64urlToBytesSafe(maybeB64Url) {
        let s = maybeB64Url.trim();
        try {
            s = decodeURIComponent(s);
        } catch (_) {}
        // Apply normalization for scanner substitutions BEFORE url-safe to base64
        s = normalizeScannerArtifacts(s);
        s = s.replace(/-/g, "+").replace(/_/g, "/");
        return b64ToBytesBrowserSafe(s);
    }
    function looksLikeHex(s) {
        const cleaned = s.replace(/[\s:]/g, "");
        return cleaned.length >= 2 && /^[0-9A-Fa-f]+$/.test(cleaned);
    }
    function hexToBytes(s) {
        const cleaned = s.replace(/[\s:]/g, "");
        const out = new Uint8Array(cleaned.length / 2);
        for (let i = 0; i < cleaned.length; i += 2)
            out[i / 2] = parseInt(cleaned.substr(i, 2), 16);
        return out;
    }

    function extractCborFromMdocUri(uri) {
        let s = uri.trim();
        const schemeMatch = s.match(/^[A-Za-z]+:/);
        if (schemeMatch) s = s.slice(schemeMatch[0].length);

        if (/^data:application\/cbor;base64,/i.test(s)) {
            const b64 = s.split(",")[1] || "";
            return b64ToBytesBrowserSafe(b64);
        }
        const qm = s.indexOf("?");
        if (qm >= 0) {
            const params = new URLSearchParams(s.slice(qm + 1));
            const cand =
                params.get("de") || params.get("data") || params.get("ep");
            if (!cand) throw new Error("mdoc URI has query but no DE param");
            if (looksLikeHex(cand)) return hexToBytes(cand);
            return b64urlToBytesSafe(cand);
        }
        if (/[;,]/.test(s)) {
            const parts = s
                .split(/[;,]/)
                .map((p) => p.trim())
                .filter(Boolean)
                .sort((a, b) => b.length - a.length);
            for (const part of parts) {
                try {
                    const sub = part.replace(/^(de2?|ep|data):/i, "");
                    if (looksLikeHex(sub)) return hexToBytes(sub);
                    return b64urlToBytesSafe(sub);
                } catch (_) {}
            }
        }
        if (looksLikeHex(s)) return hexToBytes(s);
        try {
            return b64urlToBytesSafe(s);
        } catch (e) {}
        const m = uri.match(/[A-Za-z0-9\-_]{20,}={0,2}/);
        if (m) return b64urlToBytesSafe(m[0]);
        throw new Error("Unable to locate/normalize CBOR payload in mdoc URI");
    }

    // Local correction: Web Bluetooth is a central/GATT client. Select only
    // the holder's peripheral/server UUID (key 10), never its central UUID (11).
    function tryExtractBleOptions(root) {
        const field = (value, key) => value instanceof Map
            ? value.get(key) : value?.[key];
        const methods = field(root, 2);
        if (!Array.isArray(methods))
            throw new Error("Device Engagement has no retrieval methods");
        let hasBle = false;
        for (const method of methods) {
            if (!Array.isArray(method) || method[0] !== 2) continue;
            hasBle = true;
            if (method[1] !== 1) continue;
            const options = method[2];
            const describeUuid = (bytes) => {
                if (!(bytes instanceof Uint8Array) || bytes.length !== 16) return "absent or invalid";
                const h = [...bytes].map(b => b.toString(16).padStart(2, "0")).join("");
                return `${h.slice(0,8)}-${h.slice(8,12)}-${h.slice(12,16)}-${h.slice(16,20)}-${h.slice(20)}`;
            };
            window.DevDiagnostics?.record("engagement.ble_options", {
                holderPeripheral: field(options, 0) === true,
                holderCentral: field(options, 1) === true,
                peripheralUuid: describeUuid(field(options, 10)),
                centralUuid: describeUuid(field(options, 11)),
            });
            if (field(options, 0) !== true) continue;
            const uuidBytes = field(options, 10);
            if (!(uuidBytes instanceof Uint8Array) || uuidBytes.length !== 16)
                throw new Error("Invalid BLE peripheral service UUID (key 10)");
            window.DevDiagnostics?.record("engagement.selected", {
                role: "reader central / holder peripheral", option: 10,
                serviceUuid: describeUuid(uuidBytes),
            });
            return {
                uuidBytes,
                uuidStr: null,
                addrBytes: field(options, 20) || null,
                holderPeripheral: true,
                holderCentral: field(options, 1) === true,
            };
        }
        if (hasBle) {
            window.DevDiagnostics?.record("engagement.incompatible", { reason: "Holder peripheral/server mode required" });
            throw new Error("Wallet BLE mode incompatible with Web Bluetooth: peripheral/server mode is required");
        }
        throw new Error("BLE options not found in Device Engagement");
    }

    function parseMdocUriAndDE(uri) {
        const CBOR = getCBOR();
        if (!CBOR) throw new Error("CBOR library not available");
        const deBytes = extractCborFromMdocUri(uri);
        let de;
        try {
            de = CBOR.decode(deBytes);
        } catch (_e) {
            const maybe = CBOR.decode(deBytes);
            if (
                maybe instanceof CBOR.Tagged &&
                maybe.tag === 24 &&
                maybe.value instanceof Uint8Array
            ) {
                de = CBOR.decode(maybe.value);
            } else {
                throw new Error("CBOR decode failed for Device Engagement");
            }
        }
        const bo = tryExtractBleOptions(de);
        if (!bo) throw new Error("BLE options not found in Device Engagement");
        const asUuidString = (bytes) => {
            if (!(bytes instanceof Uint8Array) || bytes.length !== 16)
                return null;
            const h = [...bytes]
                .map((b) => b.toString(16).padStart(2, "0"))
                .join("");
            return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(
                16,
                20,
            )}-${h.slice(20)}`;
        };
        const uuid = bo.uuidStr
            ? bo.uuidStr
            : bo.uuidBytes
              ? asUuidString(bo.uuidBytes)
              : null;
        const addr = bo.addrBytes
            ? Array.from(bo.addrBytes)
                  .map((b) => b.toString(16).padStart(2, "0"))
                  .join(":")
            : null;

        let coseKey = null;
        if (Array.isArray(de?.security)) {
            for (let i = 0; i < de.security.length; i++) {
                const sec = de.security[i];
                if (sec instanceof Map && sec.has(33)) {
                    coseKey = sec.get(33);
                    break;
                }
                if (typeof sec === "object" && 33 in sec) {
                    coseKey = sec[33];
                    break;
                }
            }
            if (!coseKey) {
                for (let i = 0; i < de.security.length; i++) {
                    const sec = de.security[i];
                    if (sec instanceof Map && sec.has(3)) {
                        coseKey = sec.get(3);
                        break;
                    }
                    if (typeof sec === "object" && 3 in sec) {
                        coseKey = sec[3];
                        break;
                    }
                }
            }
        } else if (de?.security) {
            const sec = de.security;
            if (sec instanceof Map) {
                if (sec.has(33)) coseKey = sec.get(33);
                else if (sec.has(3)) coseKey = sec.get(3);
            } else if (typeof sec === "object") {
                if (33 in sec) coseKey = sec[33];
                else if (3 in sec) coseKey = sec[3];
            }
        }
        if (!coseKey) {
            const CBOR = getCBOR();
            const scan = (o) => {
                if (!o) return null;
                if (
                    o instanceof CBOR.Tagged &&
                    o.tag === 24 &&
                    o.value instanceof Uint8Array
                ) {
                    try {
                        const decoded = CBOR.decode(o.value);
                        if (decoded instanceof Map) {
                            if (
                                decoded.get(1) === 2 &&
                                decoded.get(-1) &&
                                decoded.get(-2) &&
                                decoded.get(-3)
                            )
                                return decoded;
                        } else if (
                            typeof decoded === "object" &&
                            decoded[1] === 2 &&
                            decoded[-1] &&
                            decoded[-2] &&
                            decoded[-3]
                        )
                            return decoded;
                    } catch (_) {}
                }
                if (o instanceof Map) {
                    if (o.get(1) === 2 && o.get(-1) && o.get(-2) && o.get(-3))
                        return o;
                    for (const [, v] of o.entries()) {
                        const r = scan(v);
                        if (r) return r;
                    }
                } else if (typeof o === "object" && !Array.isArray(o)) {
                    if (o[1] === 2 && o[-1] && o[-2] && o[-3]) return o;
                    for (const [, v] of Object.entries(o)) {
                        const r = scan(v);
                        if (r) return r;
                    }
                } else if (Array.isArray(o)) {
                    for (let i = 0; i < o.length; i++) {
                        const r = scan(o[i]);
                        if (r) return r;
                    }
                }
                return null;
            };
            coseKey = scan(de);
        }
        if (!coseKey)
            throw new Error("mdoc ephemeral COSE_Key not found in DE");
        const getField = (k) =>
            coseKey instanceof Map ? coseKey.get(k) : coseKey[k];
        const xField = getField(-2) || getField("x");
        const yField = getField(-3) || getField("y");
        const x = new Uint8Array(xField);
        const y = new Uint8Array(yField);
        if (x.length !== 32 || y.length !== 32)
            throw new Error(
                `Invalid COSE_Key coordinates: x=${x.length}, y=${y.length}`,
            );
        const version = de instanceof Map ? de.get(0) : de[0];
        return { deBytes, uuid, addr, x, y, coseKey, info: {
            version: String(version ?? "unknown"),
            holderPeripheral: bo.holderPeripheral,
            holderCentral: bo.holderCentral,
        } };
    }

    window.DeviceEngagement = {
        b64ToBytesBrowserSafe,
        b64urlToBytesSafe,
        looksLikeHex,
        hexToBytes,
        extractCborFromMdocUri,
        tryExtractBleOptions,
        parseMdocUriAndDE,
    };
})();
