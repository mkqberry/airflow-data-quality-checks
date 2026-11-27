"""Post the alert text to a chat webhook, or just log it when none is set."""
from __future__ import annotations

import json
import logging
import os
import urllib.request

from dq.checks import CheckResult
from dq.report import build_text, has_failures

WEBHOOK_ENV = "DQ_ALERT_WEBHOOK_URL"
log = logging.getLogger(__name__)


def send_text(text: str, url: str | None = None, timeout: float = 10.0) -> bool:
    """POST {"text": ...} to the webhook. Returns True if a message was sent."""
    url = (url or os.environ.get(WEBHOOK_ENV, "")).strip()
    if not url:
        log.warning("%s is not set, alert only logged:\n%s", WEBHOOK_ENV, text)
        return False
    if not url.startswith(("https://", "http://")):
        raise ValueError(f"{WEBHOOK_ENV} must be an http(s) URL")
    body = json.dumps({"text": text}).encode("utf-8")
    request = urllib.request.Request(url, data=body, method="POST",
                                     headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        ok = 200 <= response.status < 300
    log.info("alert sent, HTTP %s", response.status)
    return ok


def notify(results: list[CheckResult], url: str | None = None) -> bool:
    """Alert only when at least one check failed. WARN results ride along in the text."""
    if not has_failures(results):
        log.info("no FAIL results, alert skipped")
        return False
    return send_text(build_text(results), url)
