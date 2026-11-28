#!/usr/bin/env python3
"""Call the authenticated MEDUSA alert-enqueue endpoint once.

Configure MEDUSA_API_URL and MEDUSA_API_TOKEN in the job environment. Plain
HTTP is accepted only for localhost/loopback; remote API URLs must use HTTPS.
"""
from __future__ import annotations

import argparse
import json
import os
import urllib.error
import urllib.request
from urllib.parse import urlsplit


def validate_api_url(api_url: str) -> str:
    parsed = urlsplit(api_url)
    if parsed.scheme not in {"https", "http"} or not parsed.hostname:
        raise ValueError("MEDUSA_API_URL must be an HTTP(S) URL")
    if parsed.username or parsed.password:
        raise ValueError("Do not embed credentials in MEDUSA_API_URL")
    host = parsed.hostname.lower()
    loopback = host in {"localhost", "127.0.0.1", "::1"}
    if parsed.scheme == "http" and not loopback:
        raise ValueError("Remote MEDUSA_API_URL must use HTTPS")
    if parsed.scheme == "https" and parsed.port not in (None, 443):
        raise ValueError("Remote MEDUSA_API_URL must use the default HTTPS port")
    if parsed.scheme == "http" and parsed.port is not None and not 1 <= parsed.port <= 65535:
        raise ValueError("Invalid local API port")
    return api_url.rstrip("/")


def call_enqueue(api_url: str, token: str, timeout_seconds: float = 8.0) -> dict:
    base_url = validate_api_url(api_url)
    url = base_url + "/operations/alerts/enqueue"
    request = urllib.request.Request(url, data=b"{}", method="POST", headers={
        "Content-Type": "application/json", "Authorization": f"Bearer {token}",
    })
    try:
        with urllib.request.urlopen(request, timeout=timeout_seconds) as response:
            if not 200 <= response.status < 300:
                raise RuntimeError(f"MEDUSA API returned HTTP {response.status}")
            payload = json.loads(response.read(200_001).decode("utf-8"))
            if not isinstance(payload, dict):
                raise RuntimeError("MEDUSA API returned an unexpected response")
            return payload
    except urllib.error.HTTPError as exc:
        raise RuntimeError(f"MEDUSA alert enqueue failed with HTTP {exc.code}") from exc


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-url", default=os.getenv("MEDUSA_API_URL"))
    parser.add_argument("--token", default=os.getenv("MEDUSA_API_TOKEN"))
    args = parser.parse_args()
    if not args.api_url or not args.token:
        parser.error("Set MEDUSA_API_URL and MEDUSA_API_TOKEN")
    if "\r" in args.token or "\n" in args.token:
        parser.error("MEDUSA_API_TOKEN must not contain line breaks")
    try:
        print(json.dumps(call_enqueue(args.api_url, args.token), ensure_ascii=False, indent=2))
    except Exception as exc:
        print(json.dumps({"status": "failed", "error": str(exc)}, ensure_ascii=False))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
