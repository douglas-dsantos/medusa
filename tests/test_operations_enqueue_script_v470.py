from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "enqueue_alerts.py"
spec = importlib.util.spec_from_file_location("medusa_enqueue_alerts_v470", SCRIPT)
enqueue = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(enqueue)


def test_enqueue_script_allows_loopback_http_and_remote_https_urls():
    assert enqueue.validate_api_url("http://127.0.0.1:8000") == "http://127.0.0.1:8000"
    assert enqueue.validate_api_url("https://medusa.example.org") == "https://medusa.example.org"
    with pytest.raises(ValueError):
        enqueue.validate_api_url("http://example.com")
    with pytest.raises(ValueError):
        enqueue.validate_api_url("https://user:pass@example.com")
    with pytest.raises(ValueError):
        enqueue.validate_api_url("https://medusa.example.org:8443")
