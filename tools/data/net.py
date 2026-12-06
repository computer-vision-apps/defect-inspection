"""Streaming HTTPS download with resume, a byte bound and a mandatory SHA-256 check."""
import hashlib
import urllib.request
from pathlib import Path
from urllib.parse import urlparse

CHUNK = 1 << 20


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for chunk in iter(lambda: stream.read(CHUNK), b""):
            digest.update(chunk)
    return digest.hexdigest()


def fetch_bytes(url: str, limit: int, timeout: float = 60) -> bytes:
    """Read a small HTTPS resource, refusing anything larger than `limit` bytes."""
    request = _request(url)
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - scheme checked in _request
        data = response.read(limit + 1)
    if len(data) > limit:
        raise ValueError(f"Response from {urlparse(url).netloc} exceeds {limit} bytes")
    return data


def download(url: str, target: Path, sha256: str, max_bytes: int, timeout: float = 60) -> None:
    """Download to `target`, keeping a `.part` file for resume, and publish it only after the hash matches."""
    if target.is_file() and sha256_file(target) == sha256:
        return
    target.parent.mkdir(parents=True, exist_ok=True)
    part = target.with_name(target.name + ".part")
    have = part.stat().st_size if part.is_file() else 0
    request = _request(url, {"Range": f"bytes={have}-"} if have else None)
    with urllib.request.urlopen(request, timeout=timeout) as response:  # noqa: S310 - scheme checked in _request
        resumed = response.status == 206
        mode = "ab" if resumed else "wb"
        total = have if resumed else 0
        with part.open(mode) as out:
            while chunk := response.read(CHUNK):
                total += len(chunk)
                if total > max_bytes:
                    raise ValueError(f"Download from {urlparse(url).netloc} exceeds {max_bytes} bytes")
                out.write(chunk)
    if sha256_file(part) != sha256:
        part.unlink()
        raise ValueError(f"SHA-256 mismatch for {target.name}; the partial download was removed")
    part.replace(target)


def _request(url: str, headers: dict[str, str] | None = None) -> urllib.request.Request:
    if urlparse(url).scheme != "https":
        raise ValueError("Only https downloads are allowed")
    return urllib.request.Request(url, headers={"User-Agent": "defect-inspection-data-tool", **(headers or {})})
