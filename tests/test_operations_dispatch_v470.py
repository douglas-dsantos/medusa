from __future__ import annotations

import importlib.util
from pathlib import Path

import pytest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "dispatch_alerts.py"
spec = importlib.util.spec_from_file_location("medusa_dispatch_alerts_v470", SCRIPT)
dispatch = importlib.util.module_from_spec(spec)
assert spec and spec.loader
spec.loader.exec_module(dispatch)


def test_webhook_requires_https_and_allowlisted_host():
    assert dispatch.validate_webhook_url("https://alerts.example.org/hook", {"alerts.example.org"}) == "https://alerts.example.org/hook"
    with pytest.raises(ValueError):
        dispatch.validate_webhook_url("http://alerts.example.org/hook", {"alerts.example.org"})
    with pytest.raises(ValueError):
        dispatch.validate_webhook_url("https://evil.example/hook", {"alerts.example.org"})
    with pytest.raises(ValueError):
        dispatch.validate_webhook_url("https://user:secret@alerts.example.org/hook", {"alerts.example.org"})
    with pytest.raises(ValueError):
        dispatch.validate_webhook_url("https://alerts.example.org:8443/hook", {"alerts.example.org"})
