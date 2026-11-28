from __future__ import annotations

import hashlib
import json
import re
import threading
import time
from dataclasses import dataclass
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import quote, urlparse
from urllib.request import Request, urlopen

USER_AGENT = "MEDUSA-research/4.2.0 (public biological reference lookup)"
MAX_RESPONSE_BYTES = 2 * 1024 * 1024
TIMEOUT_SECONDS = 12
_MIN_INTERVAL_SECONDS = 0.20
_last_request_at: dict[str, float] = {}
_rate_lock = threading.Lock()


@dataclass(frozen=True)
class AdapterResult:
    source_catalog: str
    query_type: str
    query_value: str
    requested_uri: str
    fetch_status: str
    http_status: int | None
    source_release: str
    source_release_date: str | None
    response_count: int
    response_json: dict[str, Any] | list[Any] | None
    error_code: str | None = None
    error_summary: str | None = None
    retry_after: str | None = None


class AdapterError(ValueError):
    pass


def canonical_json(value: Any) -> bytes:
    return json.dumps(value, sort_keys=True, separators=(",", ":"), ensure_ascii=False).encode("utf-8")


def sha256_hex(value: bytes) -> str:
    return hashlib.sha256(value).hexdigest()


def _pace(host_key: str) -> None:
    # Process-local conservative pacing. This does not coordinate multiple workers/hosts.
    with _rate_lock:
        now = time.monotonic()
        previous = _last_request_at.get(host_key, 0.0)
        delay = _MIN_INTERVAL_SECONDS - (now - previous)
        if delay > 0:
            time.sleep(delay)
        _last_request_at[host_key] = time.monotonic()


def _http_get(url: str, expected_host: str, accept: str = "application/json") -> tuple[int, dict[str, str], bytes]:
    _pace(expected_host)
    request = Request(url, headers={"Accept": accept, "User-Agent": USER_AGENT}, method="GET")
    try:
        with urlopen(request, timeout=TIMEOUT_SECONDS) as response:
            final = urlparse(response.geturl())
            if final.scheme != "https" or final.netloc.lower() != expected_host.lower():
                raise AdapterError("The reference service redirected outside its allow-listed HTTPS host")
            body = response.read(MAX_RESPONSE_BYTES + 1)
            headers = {k.lower(): v for k, v in response.headers.items()}
            if len(body) > MAX_RESPONSE_BYTES:
                raise OverflowError("External response exceeded the 2 MiB safety limit")
            return int(response.status), headers, body
    except HTTPError as exc:
        headers = {k.lower(): v for k, v in exc.headers.items()} if exc.headers else {}
        body = exc.read(MAX_RESPONSE_BYTES + 1)
        if len(body) > MAX_RESPONSE_BYTES:
            raise OverflowError("External error response exceeded the 2 MiB safety limit") from exc
        return int(exc.code), headers, body
    except OverflowError:
        raise
    except AdapterError:
        raise
    except TimeoutError as exc:
        raise TimeoutError("External reference request timed out") from exc
    except URLError as exc:
        reason = getattr(exc, "reason", None)
        if isinstance(reason, TimeoutError):
            raise TimeoutError("External reference request timed out") from exc
        raise ConnectionError("External reference service could not be reached") from exc


def _json_body(body: bytes) -> Any:
    try:
        return json.loads(body.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise AdapterError("The source returned a non-JSON or malformed JSON response") from exc


def _release_header(headers: dict[str, str]) -> tuple[str, str | None]:
    release = headers.get("x-uniprot-release") or headers.get("x-reactome-release") or "unreported"
    release_date = headers.get("x-uniprot-release-date") or headers.get("last-modified")
    return release[:120], release_date[:80] if release_date else None


def _make_result(
    *, source: str, query_type: str, query: str, uri: str, status: str,
    http_status: int | None, release: str = "unreported", release_date: str | None = None,
    count: int = 0, data: Any = None, error_code: str | None = None,
    error_summary: str | None = None, retry_after: str | None = None,
) -> AdapterResult:
    return AdapterResult(
        source_catalog=source, query_type=query_type, query_value=query, requested_uri=uri,
        fetch_status=status, http_status=http_status, source_release=release,
        source_release_date=release_date, response_count=count, response_json=data,
        error_code=error_code, error_summary=error_summary, retry_after=retry_after,
    )


def _error_result(source: str, query_type: str, query: str, uri: str, exc: Exception) -> AdapterResult:
    if isinstance(exc, TimeoutError):
        status, code = "timeout", "timeout"
    elif isinstance(exc, OverflowError):
        status, code = "too_large", "response_too_large"
    elif isinstance(exc, ConnectionError):
        status, code = "source_error", "connection_error"
    else:
        status, code = "invalid_response", "invalid_response"
    return _make_result(
        source=source, query_type=query_type, query=query, uri=uri, status=status,
        http_status=None, error_code=code, error_summary=str(exc)[:1000],
    )


def _hgnc(query_type: str, query: str) -> AdapterResult:
    host = "rest.genenames.org"
    field = "hgnc_id" if query_type == "hgnc_id" else "symbol"
    term = query.removeprefix("HGNC:") if field == "hgnc_id" else query
    uri = f"https://{host}/fetch/{field}/{quote(term, safe='')}"
    try:
        status, headers, body = _http_get(uri, host)
        if status == 429:
            return _make_result(source="hgnc", query_type=query_type, query=query, uri=uri,
                                status="rate_limited", http_status=status, error_code="http_429",
                                error_summary="HGNC rate limit returned HTTP 429", retry_after=headers.get("retry-after"))
        if status == 404:
            return _make_result(source="hgnc", query_type=query_type, query=query, uri=uri,
                                status="not_found", http_status=status)
        if status != 200:
            return _make_result(source="hgnc", query_type=query_type, query=query, uri=uri,
                                status="source_error", http_status=status, error_code=f"http_{status}",
                                error_summary=f"HGNC returned HTTP {status}", retry_after=headers.get("retry-after"))
        data = _json_body(body)
        if not isinstance(data, dict) or not isinstance(data.get("response"), dict):
            raise AdapterError("HGNC response did not contain the expected response object")
        response = data["response"]
        docs = response.get("docs", [])
        if not isinstance(docs, list):
            raise AdapterError("HGNC response docs field was not a list")
        # HGNC exposes lastModified via /info. Failure to fetch metadata does not invalidate the record.
        release = "unreported"
        release_date = None
        info_uri = f"https://{host}/info"
        try:
            info_status, _, info_body = _http_get(info_uri, host)
            if info_status == 200:
                info = _json_body(info_body)
                release = str(info.get("lastModified") or "unreported")[:120]
                release_date = release if release != "unreported" else None
        except Exception:
            pass
        return _make_result(source="hgnc", query_type=query_type, query=query, uri=uri,
                            status="success" if docs else "not_found", http_status=status,
                            release=release, release_date=release_date,
                            count=int(response.get("numFound", len(docs)) or 0), data=data)
    except Exception as exc:
        return _error_result("hgnc", query_type, query, uri, exc)


def _uniprot(query: str) -> AdapterResult:
    host = "rest.uniprot.org"
    uri = f"https://{host}/uniprotkb/{quote(query, safe='')}.json"
    try:
        status, headers, body = _http_get(uri, host)
        release, release_date = _release_header(headers)
        if status == 429:
            return _make_result(source="uniprot", query_type="accession", query=query, uri=uri,
                                status="rate_limited", http_status=status, release=release,
                                release_date=release_date, error_code="http_429",
                                error_summary="UniProt returned HTTP 429", retry_after=headers.get("retry-after"))
        if status == 404:
            return _make_result(source="uniprot", query_type="accession", query=query, uri=uri,
                                status="not_found", http_status=status, release=release,
                                release_date=release_date)
        if status != 200:
            return _make_result(source="uniprot", query_type="accession", query=query, uri=uri,
                                status="source_error", http_status=status, release=release,
                                release_date=release_date, error_code=f"http_{status}",
                                error_summary=f"UniProt returned HTTP {status}", retry_after=headers.get("retry-after"))
        data = _json_body(body)
        if not isinstance(data, dict) or not (data.get("primaryAccession") or data.get("uniProtkbId")):
            raise AdapterError("UniProt response did not resemble a UniProtKB entry")
        return _make_result(source="uniprot", query_type="accession", query=query, uri=uri,
                            status="success", http_status=status, release=release,
                            release_date=release_date, count=1, data=data)
    except Exception as exc:
        return _error_result("uniprot", "accession", query, uri, exc)


def _reactome(query: str) -> AdapterResult:
    host = "reactome.org"
    uri = f"https://{host}/ContentService/data/query/{quote(query, safe='-')}"
    try:
        status, headers, body = _http_get(uri, host)
        if status == 429:
            return _make_result(source="reactome", query_type="stable_id", query=query, uri=uri,
                                status="rate_limited", http_status=status, error_code="http_429",
                                error_summary="Reactome returned HTTP 429", retry_after=headers.get("retry-after"))
        if status == 404:
            return _make_result(source="reactome", query_type="stable_id", query=query, uri=uri,
                                status="not_found", http_status=status)
        if status != 200:
            return _make_result(source="reactome", query_type="stable_id", query=query, uri=uri,
                                status="source_error", http_status=status, error_code=f"http_{status}",
                                error_summary=f"Reactome returned HTTP {status}", retry_after=headers.get("retry-after"))
        data = _json_body(body)
        if not isinstance(data, dict) or not (data.get("stId") or data.get("dbId")):
            raise AdapterError("Reactome response did not contain a stable identifier or database ID")
        release = "unreported"
        release_date = None
        version_uri = f"https://{host}/ContentService/data/database/version"
        try:
            version_status, _, version_body = _http_get(version_uri, host, accept="text/plain")
            if version_status == 200:
                release = version_body.decode("utf-8", errors="replace").strip()[:120] or "unreported"
        except Exception:
            pass
        return _make_result(source="reactome", query_type="stable_id", query=query, uri=uri,
                            status="success", http_status=status, release=release,
                            release_date=release_date, count=1, data=data)
    except Exception as exc:
        return _error_result("reactome", "stable_id", query, uri, exc)


def validate_query(source_catalog: str, query_type: str, query_value: str) -> str:
    value = query_value.strip()
    if source_catalog == "hgnc":
        if query_type not in {"symbol", "hgnc_id"}:
            raise ValueError("HGNC query_type must be symbol or hgnc_id")
        if query_type == "hgnc_id":
            if value.startswith("HGNC:"):
                value = value[5:]
            if not re.fullmatch(r"[0-9]{1,8}", value):
                raise ValueError("HGNC ID must be numeric, optionally prefixed with HGNC:")
        elif not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]{0,49}", value):
            raise ValueError("HGNC symbol contains unsupported characters")
    elif source_catalog == "uniprot":
        if query_type != "accession":
            raise ValueError("UniProt query_type must be accession")
        if not re.fullmatch(r"[A-NR-Z][0-9](?:[A-Z][A-Z0-9]{2}[0-9]){1,2}|[OPQ][0-9][A-Z0-9]{3}[0-9]", value):
            raise ValueError("UniProt accession does not match the supported accession format")
    elif source_catalog == "reactome":
        if query_type != "stable_id":
            raise ValueError("Reactome query_type must be stable_id")
        if not re.fullmatch(r"R-[A-Z]{3}-[0-9]+", value):
            raise ValueError("Reactome stable ID must match R-XXX-numeric format")
    else:
        raise ValueError("Unsupported external reference source")
    return value


def fetch_external_record(source_catalog: str, query_type: str, query_value: str) -> AdapterResult:
    value = validate_query(source_catalog, query_type, query_value)
    if source_catalog == "hgnc":
        return _hgnc(query_type, value)
    if source_catalog == "uniprot":
        return _uniprot(value)
    return _reactome(value)
