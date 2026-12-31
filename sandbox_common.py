"""Shared configuration and HTTP helpers for the standalone sandbox UI."""

from __future__ import annotations

import base64
import io
import json
import os
from collections.abc import Mapping
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urljoin, urlsplit, urlunsplit

import qrcode
import requests

SANDBOX_SECRETS_PATH = Path(__file__).resolve().with_name("sandbox-secrets.json")
DEFAULT_HUB_API_BASE_URLS = {
    "local": "http://192.168.0.65:5000",
    "aws": "https://openid4vc-hub.com",
}


def scenario_number(previous: dict[str, int], profile: str, raw: Mapping) -> int:
    """Allow gaps for retired URLs without assigning a number twice."""
    last = previous.get(profile, 0)
    number = raw.get("test_number", last + 1)
    if type(number) is not int or number <= last:
        raise RuntimeError(f"Invalid or duplicate test number for {profile}")
    previous[profile] = number
    return number


def load_sandbox_api_keys(path: Path = SANDBOX_SECRETS_PATH) -> dict[str, str]:
    """Load sandbox API keys without exposing them to browser-side code."""

    if not path.is_file():
        return {}
    try:
        document = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise RuntimeError(f"Cannot read {path.name}: {error}") from error

    if not isinstance(document, dict):
        raise TypeError(f"{path.name} must contain an object")
    api_keys = document.get("api_keys")
    if not isinstance(api_keys, dict):
        raise TypeError(f"{path.name} must contain an api_keys object")
    return {
        str(target).strip(): api_key.strip()
        for target, api_key in api_keys.items()
        if str(target).strip() and isinstance(api_key, str) and api_key.strip()
    }


@dataclass(frozen=True)
class SandboxSettings:
    target: str
    hub_api_base_url: str
    api_key: str
    secrets_path: Path = SANDBOX_SECRETS_PATH
    session_expires_in: int = 300
    request_timeout: float = 10.0
    dc_api_origin: str = ""

    @property
    def browser_origin(self):
        return self.dc_api_origin or (
            "https://sandbox.openid4vc-hub.com" if self.target == "aws" else ""
        )

    @classmethod
    def from_environment(
        cls,
        *,
        secrets_path: Path = SANDBOX_SECRETS_PATH,
        hub_api_base_url: str | None = None,
    ) -> SandboxSettings:
        target = os.getenv("MYENV", "local").strip().lower()
        if target not in DEFAULT_HUB_API_BASE_URLS:
            raise RuntimeError("MYENV must be 'local' or 'aws'")
        api_keys = load_sandbox_api_keys(secrets_path)
        return cls(
            target=target,
            hub_api_base_url=(
                hub_api_base_url or os.getenv("HUB_API_BASE_URL")
                or DEFAULT_HUB_API_BASE_URLS[target]
            ).rstrip("/"),
            api_key=api_keys.get(target, ""),
            dc_api_origin=os.environ.get("SANDBOX_DC_API_ORIGIN", "").strip(),
            secrets_path=secrets_path,
        )


def api_headers(settings: SandboxSettings) -> dict[str, str]:
    if not settings.api_key:
        raise RuntimeError(
            f"api_keys.{settings.target} is required in {settings.secrets_path.name}"
        )
    return {
        "X-API-Key": settings.api_key,
        "Accept": "application/json",
        "Content-Type": "application/json",
    }


def hub_url(settings: SandboxSettings, path: str) -> str:
    return urljoin(settings.hub_api_base_url + "/", path.lstrip("/"))


def response_json_or_text(response: requests.Response) -> dict[str, Any]:
    try:
        value = response.json()
        return value if isinstance(value, dict) else {"response": value}
    except ValueError:
        return {
            "error": "non_json_response",
            "error_description": response.text[:2000],
        }


def fetch_public_json(
    settings: SandboxSettings,
    url: str,
    *,
    accept: str = "application/json",
    via_configured_hub: bool = False,
) -> dict[str, Any]:
    """Fetch a public Hub JSON document without forwarding the API key."""

    _require_protocol_url(url)
    response = _get_protocol_resource(
        settings,
        url,
        accept=accept,
        via_configured_hub=via_configured_hub,
    )
    document = response_json_or_text(response)
    if response.status_code != 200:
        raise RuntimeError(
            f"Hub returned HTTP {response.status_code}: "
            + json.dumps(document, ensure_ascii=False)
        )
    return document


def fetch_public_text(
    settings: SandboxSettings,
    url: str,
    *,
    accept: str,
    via_configured_hub: bool = False,
) -> str:
    """Fetch a public text protocol artifact without forwarding the API key."""

    _require_protocol_url(url)
    response = _get_protocol_resource(
        settings,
        url,
        accept=accept,
        via_configured_hub=via_configured_hub,
    )
    if response.status_code != 200:
        raise RuntimeError(f"Hub returned HTTP {response.status_code}")
    return response.text


def fetch_public_text_post(
    settings: SandboxSettings,
    url: str,
    *,
    accept: str,
    data: Mapping[str, str] | None = None,
    via_configured_hub: bool = False,
) -> str:
    """Fetch a public text protocol artifact with an HTTP form POST."""

    _require_protocol_url(url)
    request_arguments = {
        "headers": {
            "Accept": accept,
            "Content-Type": "application/x-www-form-urlencoded",
        },
        "data": data or {},
        "timeout": settings.request_timeout,
        "allow_redirects": False,
    }
    effective_url = _url_on_configured_hub(settings, url) if via_configured_hub else url
    try:
        response = requests.post(effective_url, **request_arguments)
    except requests.RequestException:
        fallback_url = _url_on_configured_hub(settings, url)
        if fallback_url == effective_url:
            raise
        response = requests.post(fallback_url, **request_arguments)
    if response.status_code != 200:
        raise RuntimeError(f"Hub returned HTTP {response.status_code}")
    return response.text


def well_known_url(identifier: str, well_known_name: str) -> str:
    """Insert a well-known name before an RFC 8414-style issuer path."""

    parsed = urlsplit(identifier)
    if parsed.scheme not in {"http", "https"} or not parsed.netloc:
        raise ValueError("The protocol identifier must be an absolute HTTP(S) URL")
    path = parsed.path.rstrip("/")
    return urlunsplit(
        (
            parsed.scheme,
            parsed.netloc,
            f"/.well-known/{well_known_name}{path}",
            "",
            "",
        )
    )


def decode_compact_jwt_json(compact: str) -> dict[str, Any]:
    """Decode a compact JWT for display only; cryptographic validation is unchanged."""

    parts = compact.split(".")
    if len(parts) != 3:
        raise ValueError("The Authorization Request is not a compact signed JWT")
    return {
        "protected_header": _decode_base64url_json(parts[0]),
        "payload": _decode_base64url_json(parts[1]),
    }


def pretty_json(value: Any) -> str:
    return json.dumps(value, indent=2, ensure_ascii=False)


def _require_protocol_url(url: str) -> None:
    candidate = urlsplit(url)
    if (
        candidate.scheme not in {"http", "https"}
        or not candidate.netloc
        or candidate.username is not None
        or candidate.password is not None
    ):
        raise ValueError(
            "The protocol URL must be an absolute HTTP(S) URL without credentials"
        )


def _get_protocol_resource(
    settings: SandboxSettings,
    url: str,
    *,
    accept: str,
    via_configured_hub: bool,
) -> requests.Response:
    request_arguments = {
        "headers": {"Accept": accept},
        "timeout": settings.request_timeout,
        "allow_redirects": False,
    }
    effective_url = _url_on_configured_hub(settings, url) if via_configured_hub else url
    try:
        return requests.get(effective_url, **request_arguments)
    except requests.RequestException:
        fallback_url = _url_on_configured_hub(settings, url)
        if fallback_url == effective_url:
            raise
        return requests.get(fallback_url, **request_arguments)


def _url_on_configured_hub(settings: SandboxSettings, url: str) -> str:
    advertised = urlsplit(url)
    configured_hub = urlsplit(settings.hub_api_base_url)
    return urlunsplit(
        (
            configured_hub.scheme,
            configured_hub.netloc,
            advertised.path,
            advertised.query,
            "",
        )
    )


def _decode_base64url_json(value: str) -> Any:
    padding = "=" * (-len(value) % 4)
    try:
        decoded = base64.urlsafe_b64decode(value + padding)
        return json.loads(decoded.decode("utf-8"))
    except (ValueError, UnicodeDecodeError, json.JSONDecodeError) as error:
        raise ValueError("The Authorization Request contains invalid JSON") from error


def qr_data_uri(content: str) -> str:
    image = qrcode.make(content)
    output = io.BytesIO()
    image.save(output, format="PNG")
    encoded = base64.b64encode(output.getvalue()).decode("ascii")
    return f"data:image/png;base64,{encoded}"


def is_smartphone_request(headers: Mapping[str, str]) -> bool:
    """Identify smartphone browsers without classifying tablets as phones."""

    mobile_hint = headers.get("Sec-CH-UA-Mobile", "").strip()
    if mobile_hint in {"?0", "?1"}:
        return mobile_hint == "?1"

    user_agent = headers.get("User-Agent", "").lower()
    return any(
        marker in user_agent
        for marker in ("iphone", "ipod", "windows phone", "iemobile", "opera mini")
    ) or ("android" in user_agent and "mobile" in user_agent)
