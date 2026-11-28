from __future__ import annotations

import csv
import gzip
import hashlib
import os
import re
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import urlparse
from urllib.request import HTTPRedirectHandler, Request, build_opener, urlopen

ALLOWED_HOSTS = {"ftp.ncbi.nlm.nih.gov", "www.ebi.ac.uk", "ftp.ensembl.org", "ftp.sra.ebi.ac.uk", "pmc.ncbi.nlm.nih.gov", "cdn.ncbi.nlm.nih.gov"}
USER_AGENT = "MEDUSA-research-workflow/4.93.0-RI4 (reproducibility; no clinical use)"

@dataclass(frozen=True)
class DownloadResult:
    url: str
    path: str
    size_bytes: int
    sha256: str
    md5: str
    etag: str | None
    last_modified: str | None


def validate_download_url(url: str, allowed_hosts: set[str] = ALLOWED_HOSTS) -> None:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.hostname or parsed.hostname.lower() not in allowed_hosts:
        raise ValueError(f"Download URL must use HTTPS and an approved host: {url}")
    if parsed.username or parsed.password:
        raise ValueError("Credentials in download URLs are not allowed")
    if parsed.port not in (None, 443):
        raise ValueError("Only the default HTTPS port 443 is allowed")


class _AllowlistedRedirectHandler(HTTPRedirectHandler):
    """Reject redirects to hosts outside the explicit HTTPS allowlist."""
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        validate_download_url(newurl)
        return super().redirect_request(req, fp, code, msg, headers, newurl)


def safe_urlopen(request: Request, timeout: int = 60):
    """Open an allowlisted HTTPS URL and enforce the host allowlist on redirects."""
    validate_download_url(request.full_url)
    opener = build_opener(_AllowlistedRedirectHandler())
    return opener.open(request, timeout=timeout)


def file_hashes(path: Path) -> tuple[str, str, int]:
    sha = hashlib.sha256()
    md5 = hashlib.md5(usedforsecurity=False)
    size = 0
    with path.open("rb") as handle:
        while True:
            block = handle.read(1024 * 1024)
            if not block:
                break
            sha.update(block)
            md5.update(block)
            size += len(block)
    return sha.hexdigest(), md5.hexdigest(), size


def _validate_gzip(path: Path) -> None:
    if path.suffix == ".gz" or path.name.endswith(".fastq.gz"):
        try:
            with gzip.open(path, "rb") as handle:
                while handle.read(4 * 1024 * 1024):
                    pass
        except (OSError, EOFError) as exc:
            raise ValueError(f"Invalid/truncated gzip file: {path.name}") from exc


class _FatalDownloadError(ValueError):
    """Non-retryable download validation error."""


def _parse_content_range_start(header: str | None, expected_start: int, expected_size: int | None) -> bool:
    if not header:
        return False
    m = re.fullmatch(r"bytes\s+(\d+)-(\d+)/(\d+|\*)", header.strip(), re.IGNORECASE)
    if not m:
        return False
    start = int(m.group(1))
    total_raw = m.group(3)
    if start != expected_start:
        return False
    if expected_size is not None and total_raw != "*" and int(total_raw) != expected_size:
        return False
    return True


def _verify_complete_file(
    path: Path,
    *,
    expected_md5: str | None,
    expected_size: int | None,
    url: str,
    headers_seen: dict[str, str | None],
) -> tuple[str, str, int]:
    if expected_size is not None and path.stat().st_size != expected_size:
        raise ValueError(f"Downloaded {path.stat().st_size} bytes; expected {expected_size}")
    _validate_gzip(path)
    sha, md5, size = file_hashes(path)
    if expected_md5 and md5.lower() != expected_md5.lower():
        raise _FatalDownloadError(f"MD5 mismatch for {path.name}: expected {expected_md5}, got {md5}")
    return sha, md5, size


def download_file(
    url: str,
    destination: str | Path,
    *,
    expected_md5: str | None = None,
    expected_size: int | None = None,
    max_bytes: int = 20 * 1024**3,
    retries: int = 6,
    timeout: int = 60,
    opener: Callable = safe_urlopen,
) -> DownloadResult:
    """Atomic HTTPS downloader with HTTP Range resume, size limits, retries and integrity checks."""
    validate_download_url(url)
    if expected_size is not None and (expected_size < 0 or expected_size > max_bytes):
        raise ValueError("Expected download size is outside the configured limit")
    if expected_md5 and not re.fullmatch(r"[0-9a-fA-F]{32}", expected_md5):
        raise ValueError("expected_md5 must be 32 hexadecimal characters")
    path = Path(destination).expanduser().resolve()
    path.parent.mkdir(parents=True, exist_ok=True)
    part = path.with_name(path.name + ".part")
    last_error: Exception | None = None
    headers_seen: dict[str, str | None] = {}
    for attempt in range(1, retries + 1):
        try:
            resume_from = 0
            if part.exists():
                existing = part.stat().st_size
                if expected_size is not None and existing == expected_size:
                    sha, md5, size = _verify_complete_file(
                        part, expected_md5=expected_md5, expected_size=expected_size, url=url, headers_seen=headers_seen
                    )
                    os.replace(part, path)
                    return DownloadResult(url, str(path), size, sha, md5, headers_seen.get("etag"), headers_seen.get("last_modified"))
                if expected_size is not None and 0 < existing < expected_size:
                    resume_from = existing
                else:
                    part.unlink(missing_ok=True)

            req_headers = {"User-Agent": USER_AGENT, "Accept-Encoding": "identity"}
            if resume_from > 0:
                req_headers["Range"] = f"bytes={resume_from}-"
            request = Request(url, headers=req_headers)
            with opener(request, timeout=timeout) as response:
                status = getattr(response, "status", 200)
                if resume_from > 0 and status == 206:
                    content_range = response.headers.get("Content-Range")
                    if content_range is not None and not _parse_content_range_start(content_range, resume_from, expected_size):
                        part.unlink(missing_ok=True)
                        raise ValueError(f"Invalid Content-Range header during resume: {content_range}")
                    file_mode = "ab"
                    written = resume_from
                elif status == 200:
                    resume_from = 0
                    content_length = response.headers.get("Content-Length")
                    if content_length and int(content_length) > max_bytes:
                        raise _FatalDownloadError(f"Remote file exceeds configured max_bytes={max_bytes}")
                    file_mode = "wb"
                    written = 0
                else:
                    raise _FatalDownloadError(f"Expected HTTP 200, received {status}")

                headers_seen = {
                    "etag": response.headers.get("ETag"),
                    "last_modified": response.headers.get("Last-Modified"),
                }
                with part.open(file_mode) as out:
                    while True:
                        block = response.read(1024 * 1024)
                        if not block:
                            break
                        written += len(block)
                        if written > max_bytes or (expected_size is not None and written > expected_size):
                            part.unlink(missing_ok=True)
                            raise _FatalDownloadError(f"Download exceeded max_bytes={max_bytes} or expected_size={expected_size}")
                        out.write(block)
                    out.flush()
                    os.fsync(out.fileno())
            sha, md5, size = _verify_complete_file(
                part, expected_md5=expected_md5, expected_size=expected_size, url=url, headers_seen=headers_seen
            )
            os.replace(part, path)
            return DownloadResult(url, str(path), size, sha, md5, headers_seen.get("etag"), headers_seen.get("last_modified"))
        except _FatalDownloadError as exc:
            last_error = exc
            part.unlink(missing_ok=True)
            break
        except HTTPError as exc:
            last_error = exc
            if exc.code == 416:
                part.unlink(missing_ok=True)
            elif exc.code in {400, 401, 403, 404, 410}:
                part.unlink(missing_ok=True)
                break
            if attempt < retries:
                time.sleep(min(2 ** (attempt - 1), 8))
        except (URLError, TimeoutError, OSError, ValueError) as exc:
            last_error = exc
            # Discard corrupt payloads; retain valid partial downloads so the next attempt can HTTP Range resume.
            if isinstance(exc, ValueError) and ("Invalid/truncated gzip" in str(exc) or "MD5 mismatch" in str(exc)):
                part.unlink(missing_ok=True)
            if attempt < retries:
                time.sleep(min(2 ** (attempt - 1), 8))
    raise RuntimeError(f"Download failed after {retries} attempt(s): {last_error}") from last_error


def validate_supplementary_csv_file(path: Path) -> None:
    """Reject non-CSV payloads such as PMC HTML or Proof-of-Work interstitial pages."""
    if not path.is_file():
        raise ValueError(f"Supplementary file does not exist: {path}")
    prefix = path.read_bytes()[:4096]
    lowered = prefix.decode("utf-8", errors="replace").lstrip().lower()
    if (
        lowered.startswith("<")
        or "<html" in lowered
        or "<!doctype" in lowered
        or "cloudpmc-viewer-pow" in lowered
        or "pow_challenge" in lowered
    ):
        raise ValueError(
            f"{path.name} is an HTML/Proof-of-Work interstitial page rather than a CSV table; "
            "download the supplementary CSVs manually in a browser and place them in published_reference/."
        )
    with path.open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.reader(stream)
        header = next(reader, None)
        first_row = next(reader, None)
    if not header or len(header) < 2 or not first_row:
        raise ValueError(f"{path.name} does not contain a valid multi-column CSV header and data row")
