"""Sandbox-only simulation of a delayed business decision through the public API."""

import logging
import threading
import time

import requests

from sandbox_common import api_headers, hub_url, response_json_or_text

logger = logging.getLogger(__name__)


def start_deferred_decision_worker(settings, issuance_id, *, delay_seconds=30):
    # No Flask context, database access, Wallet artifacts or browser credentials.
    threading.Thread(
        target=_run_deferred_decision,
        args=(settings, issuance_id, delay_seconds),
        daemon=True,
        name="sandbox-deferred-decision",
    ).start()


def _run_deferred_decision(settings, issuance_id, delay_seconds):
    deadline = time.monotonic() + settings.session_expires_in
    pending_since = {}
    decided = set()
    try:
        while time.monotonic() < deadline:
            response = requests.get(
                hub_url(settings, f"/api/v1/issuances/{issuance_id}"),
                headers=api_headers(settings), timeout=settings.request_timeout,
            )
            if response.status_code != 200:
                logger.warning("Sandbox deferred polling failed (HTTP %s)", response.status_code)
                return
            body = response_json_or_text(response)
            if body.get("status") in {"completed", "failed", "expired"}:
                return
            credentials = body.get("credentials", [])
            for item in credentials:
                item_id = item.get("item_id")
                if item.get("deferred_status") != "pending" or item_id is None or item_id in decided:
                    continue
                now = time.monotonic()
                pending_since.setdefault(item_id, now)
                if now - pending_since[item_id] < delay_seconds:
                    continue
                decision = requests.post(
                    hub_url(settings, f"/api/v1/issuances/{issuance_id}/credentials/{item_id}/decision"),
                    headers=api_headers(settings), json={"decision": "ready"},
                    timeout=settings.request_timeout,
                )
                if decision.status_code != 204:
                    logger.warning("Sandbox deferred decision failed (HTTP %s)", decision.status_code)
                    return
                decided.add(item_id)
            if decided and all(item.get("item_id") in decided for item in credentials):
                return
            time.sleep(1)
    except (requests.RequestException, RuntimeError):
        # Exception messages can contain headers/URLs; never log their contents.
        logger.warning("Sandbox deferred worker could not reach the Application API")
