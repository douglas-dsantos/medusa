#!/usr/bin/env python3
"""Deliver queued MEDUSA alerts to one explicitly allow-listed HTTPS webhook.

Configure MEDUSA_ALERT_WEBHOOK_URL and MEDUSA_ALERT_WEBHOOK_ALLOWED_HOSTS in
process environment. API users cannot choose a delivery URL; redirects are not
followed. This script runs once and should be scheduled externally.
"""
from __future__ import annotations

import argparse
import json
import os
import ssl
import urllib.error
import urllib.request
from datetime import datetime, timedelta, timezone
from urllib.parse import urlsplit

from sqlalchemy import select

from medusa.database import SessionLocal
from medusa.domain.models import BiologicalAlertOutbox


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


def validate_webhook_url(url: str, allowed_hosts: set[str]) -> str:
    parsed = urlsplit(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password:
        raise ValueError("Webhook must be an HTTPS URL without embedded credentials")
    if parsed.port not in (None, 443):
        raise ValueError("Webhook must use the default HTTPS port")
    host = parsed.hostname.lower().rstrip(".")
    if host not in {x.lower().rstrip(".") for x in allowed_hosts if x.strip()}:
        raise ValueError("Webhook host is not in MEDUSA_ALERT_WEBHOOK_ALLOWED_HOSTS")
    return url


def dispatch_pending(limit: int = 100, timeout_seconds: float = 5.0) -> list[dict]:
    raw_url = os.getenv("MEDUSA_ALERT_WEBHOOK_URL", "")
    allowed_hosts = set(filter(None, os.getenv("MEDUSA_ALERT_WEBHOOK_ALLOWED_HOSTS", "").split(",")))
    if not raw_url or not allowed_hosts:
        raise RuntimeError("Configure MEDUSA_ALERT_WEBHOOK_URL and MEDUSA_ALERT_WEBHOOK_ALLOWED_HOSTS")
    url = validate_webhook_url(raw_url, allowed_hosts)
    token = os.getenv("MEDUSA_ALERT_WEBHOOK_TOKEN", "")
    opener = urllib.request.build_opener(_NoRedirect(), urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    now = datetime.now(timezone.utc)
    outcomes = []
    with SessionLocal() as db:
        rows = db.scalars(select(BiologicalAlertOutbox)
            .where(BiologicalAlertOutbox.status.in_(["pending", "failed"]),
                   BiologicalAlertOutbox.next_attempt_at <= now,
                   BiologicalAlertOutbox.attempt_count < 8)
            .order_by(BiologicalAlertOutbox.created_at).limit(max(1, min(limit, 500)))).all()
        for row in rows:
            body = json.dumps(row.payload_json, separators=(",", ":"), ensure_ascii=False).encode("utf-8")
            headers = {"Content-Type": "application/json", "Idempotency-Key": row.dedupe_key}
            if token:
                headers["Authorization"] = f"Bearer {token}"
            request = urllib.request.Request(url, data=body, headers=headers, method="POST")
            row.attempt_count += 1
            row.last_attempt_at = now
            try:
                with opener.open(request, timeout=timeout_seconds) as response:
                    if not 200 <= response.status < 300:
                        raise RuntimeError(f"Webhook returned HTTP {response.status}")
                    row.status = "sent"
                    row.delivered_at = datetime.now(timezone.utc)
                    row.last_error = None
                    outcomes.append({"alert_id": row.alert_id, "status": "sent"})
            except Exception as exc:
                row.status = "failed"
                row.last_error = f"{type(exc).__name__}: {str(exc)}"[:1000]
                row.next_attempt_at = now + timedelta(seconds=min(3600, 60 * (2 ** min(row.attempt_count - 1, 6))))
                outcomes.append({"alert_id": row.alert_id, "status": "failed", "error": row.last_error[:200]})
            db.commit()
    return outcomes


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--limit", type=int, default=100)
    args = parser.parse_args()
    try:
        outcomes = dispatch_pending(limit=args.limit)
    except Exception as exc:
        print(json.dumps({"status": "not_configured_or_failed", "error": str(exc)}))
        return 2
    print(json.dumps({"status": "complete", "outcomes": outcomes}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
