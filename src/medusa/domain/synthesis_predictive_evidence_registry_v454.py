"""MEDUSA V4.54.0: append-only evidence registry for sequential research.

The registry records predeclared hypotheses and evidence events adapted to a
single declared filtration. A running maximum of a valid e-process gives an
anytime-valid p-process by Ville's inequality. The registry verifies order
and digests; it cannot certify the statistical validity of an upstream
e-process supplied by a researcher.
"""
from __future__ import annotations
from hashlib import sha256
import json, math
from typing import Any

VERSION = "4.54.0"
METHOD_VERSION = "1.0.0"
SCHEMA = "medusa.v454.prequential-evidence-registry.v1"


def _canonical(obj: Any) -> bytes:
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False, allow_nan=False).encode("utf-8")


def _digest(value: str, name: str) -> str:
    value = str(value).lower()
    if len(value) != 64 or any(c not in "0123456789abcdef" for c in value):
        raise ValueError(f"{name} must be a SHA-256 hex digest")
    return value


def create_registry(*, protocol_digest: str, filtration_id: str, hypotheses: list[dict[str, str]], preregistered: bool) -> dict[str, Any]:
    if preregistered is not True:
        raise ValueError("hypotheses must be preregistered before evidence is observed")
    protocol_digest = _digest(protocol_digest, "protocol_digest")
    if not isinstance(filtration_id, str) or len(filtration_id.strip()) < 4:
        raise ValueError("filtration_id must be a nonempty stable identifier")
    if not isinstance(hypotheses, list) or not hypotheses:
        raise ValueError("at least one hypothesis must be declared")
    declared = {}
    for item in hypotheses:
        if not isinstance(item, dict) or set(item) != {"hypothesis_id", "description", "null_digest"}:
            raise ValueError("each hypothesis must contain hypothesis_id, description, null_digest")
        hid = str(item["hypothesis_id"]).strip()
        desc = str(item["description"]).strip()
        nd = _digest(item["null_digest"], "null_digest")
        if not hid or len(desc) < 8 or hid in declared:
            raise ValueError("hypothesis ids must be unique and descriptions substantive")
        declared[hid] = {"description": desc, "null_digest": nd}
    registry = {"schema": SCHEMA, "application_version": VERSION, "method_version": METHOD_VERSION,
                "protocol_digest": protocol_digest, "filtration_id": filtration_id,
                "hypotheses": declared, "events": [], "last_time_by_hypothesis": {},
                "synthetic_only": True, "clinical_use_authorized": False,
                "production_pooling_authorized": False}
    registry["registry_digest"] = sha256(_canonical({k:v for k,v in registry.items() if k != "registry_digest"})).hexdigest()
    return registry


def append_evidence_event(registry: dict[str, Any], *, hypothesis_id: str, time_index: int,
                          e_process_value: float, information_set_digest: str,
                          filtration_id: str, conditional_validity_attested: bool) -> dict[str, Any]:
    if not isinstance(registry, dict) or registry.get("schema") != SCHEMA:
        raise ValueError("unsupported evidence registry")
    if filtration_id != registry.get("filtration_id"):
        raise ValueError("event filtration_id must match the preregistered common filtration")
    if conditional_validity_attested is not True:
        raise ValueError("upstream e-process conditional validity must be explicitly attested")
    hid = str(hypothesis_id)
    if hid not in registry.get("hypotheses", {}):
        raise ValueError("hypothesis was not preregistered")
    if isinstance(time_index, bool) or not isinstance(time_index, int) or time_index < 1:
        raise ValueError("time_index must be a positive integer")
    last = int(registry["last_time_by_hypothesis"].get(hid, 0))
    if time_index <= last:
        raise ValueError("time_index must increase strictly within each hypothesis stream")
    value = float(e_process_value)
    if not math.isfinite(value) or value < 0:
        raise ValueError("e_process_value must be finite and nonnegative")
    info_digest = _digest(information_set_digest, "information_set_digest")
    prev = registry["events"][-1]["event_digest"] if registry["events"] else registry["registry_digest"]
    event = {"sequence": len(registry["events"])+1, "hypothesis_id": hid, "time_index": time_index,
             "e_process_value": value, "information_set_digest": info_digest,
             "filtration_id": filtration_id, "conditional_validity_attested": True,
             "previous_digest": prev}
    event["event_digest"] = sha256(_canonical(event)).hexdigest()
    registry["events"].append(event)
    registry["last_time_by_hypothesis"][hid] = time_index
    return event.copy()


def verify_registry(registry: dict[str, Any]) -> dict[str, Any]:
    if not isinstance(registry, dict) or registry.get("schema") != SCHEMA:
        raise ValueError("unsupported evidence registry")
    base = {k:v for k,v in registry.items() if k not in {"registry_digest", "events", "last_time_by_hypothesis"}}
    expected_registry = sha256(_canonical({**base, "events": [], "last_time_by_hypothesis": {}, "registry_digest": None})).hexdigest()
    # The creation digest is independently recomputed from the original stable declaration.
    declared_payload = {"schema": registry["schema"], "application_version": registry["application_version"],
                        "method_version": registry["method_version"], "protocol_digest": registry["protocol_digest"],
                        "filtration_id": registry["filtration_id"], "hypotheses": registry["hypotheses"],
                        "events": [], "last_time_by_hypothesis": {}, "synthetic_only": True,
                        "clinical_use_authorized": False, "production_pooling_authorized": False}
    root_digest = sha256(_canonical(declared_payload)).hexdigest()
    # Registry root is fixed at creation; a mutated declaration is detected by checking event roots and digest.
    if registry.get("registry_digest") != root_digest:
        raise ValueError("registry declaration digest mismatch")
    previous = root_digest
    last: dict[str,int] = {}
    maxima: dict[str,float] = {}
    for i, event in enumerate(registry.get("events", []), start=1):
        body = {k:v for k,v in event.items() if k != "event_digest"}
        digest = sha256(_canonical(body)).hexdigest()
        if event.get("sequence") != i or event.get("previous_digest") != previous or event.get("event_digest") != digest:
            raise ValueError("event hash chain is broken or altered")
        hid = event["hypothesis_id"]
        if hid not in registry["hypotheses"] or event["filtration_id"] != registry["filtration_id"]:
            raise ValueError("event references an undeclared hypothesis or filtration")
        t = int(event["time_index"])
        if t <= last.get(hid, 0):
            raise ValueError("event time is not strictly increasing")
        value = float(event["e_process_value"])
        if not math.isfinite(value) or value < 0 or not event.get("conditional_validity_attested"):
            raise ValueError("invalid evidence event")
        last[hid] = t
        maxima[hid] = max(maxima.get(hid, 1.0), value)
        previous = digest
    if last != registry.get("last_time_by_hypothesis", {}):
        raise ValueError("time index ledger does not match events")
    return {"valid": True, "event_count": len(registry["events"]), "hypothesis_count": len(registry["hypotheses"]),
            "filtration_id": registry["filtration_id"], "last_chain_digest": previous,
            "running_maxima": maxima, "anytime_p_values": {k:min(1.0, 1.0/v) for k,v in maxima.items()},
            "scope": "registry integrity only; statistical validity of upstream e-processes is externally attested"}
