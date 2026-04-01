"""Fetch package metadata from PyPI and npm registries."""

import time
import sys
from dataclasses import dataclass
from datetime import datetime, timezone

import requests


@dataclass
class PackageMetadata:
    """Metadata fetched from a package registry."""
    name: str
    ecosystem: str
    latest_version: str = ""
    last_updated: datetime | None = None
    days_since_update: int = 0
    maintainer_count: int = 0
    size_bytes: int = 0  # distribution/tarball size
    weekly_downloads: int = 0
    homepage: str = ""
    summary: str = ""
    license: str = ""
    # Reverse dependency count (how many packages depend on this)
    dependents_count: int = 0


def _safe_get(url: str, timeout: int = 10) -> requests.Response | None:
    try:
        resp = requests.get(url, timeout=timeout)
        if resp.status_code == 200:
            return resp
    except requests.RequestException:
        pass
    return None


def fetch_pypi_metadata(name: str) -> PackageMetadata:
    """Fetch metadata from PyPI JSON API."""
    meta = PackageMetadata(name=name, ecosystem="python")

    resp = _safe_get(f"https://pypi.org/pypi/{name}/json")
    if not resp:
        # Try with underscores replaced by hyphens and vice versa
        alt = name.replace("-", "_") if "-" in name else name.replace("_", "-")
        resp = _safe_get(f"https://pypi.org/pypi/{alt}/json")
    if not resp:
        return meta

    data = resp.json()
    info = data.get("info", {})

    meta.latest_version = info.get("version", "")
    meta.summary = info.get("summary", "")
    meta.homepage = info.get("home_page", "") or info.get("project_url", "")
    meta.license = info.get("license", "") or ""

    # Maintainer count: author + maintainer (rough proxy)
    maintainers = set()
    if info.get("author"):
        maintainers.add(info["author"])
    if info.get("maintainer"):
        maintainers.add(info["maintainer"])
    if info.get("author_email"):
        for email in info["author_email"].split(","):
            maintainers.add(email.strip())
    if info.get("maintainer_email"):
        for email in info["maintainer_email"].split(","):
            maintainers.add(email.strip())
    meta.maintainer_count = max(1, len(maintainers))

    # Last update from latest release upload time
    releases = data.get("releases", {})
    latest_files = releases.get(meta.latest_version, [])
    if not latest_files:
        # Try urls
        latest_files = data.get("urls", [])

    if latest_files:
        upload_times = []
        total_size = 0
        for f in latest_files:
            if f.get("upload_time_iso_8601"):
                try:
                    t = datetime.fromisoformat(f["upload_time_iso_8601"].replace("Z", "+00:00"))
                    upload_times.append(t)
                except (ValueError, TypeError):
                    pass
            total_size += f.get("size", 0)

        if upload_times:
            meta.last_updated = max(upload_times)
            meta.days_since_update = (datetime.now(timezone.utc) - meta.last_updated).days

        # Use sdist or wheel size
        sizes = [f.get("size", 0) for f in latest_files if f.get("size")]
        if sizes:
            meta.size_bytes = min(sizes)  # smallest dist (usually sdist)

    # Download stats from PyPI Stats API (optional, may be rate-limited)
    stats_resp = _safe_get(f"https://pypistats.org/api/packages/{name}/recent")
    if stats_resp:
        stats = stats_resp.json()
        meta.weekly_downloads = stats.get("data", {}).get("last_week", 0)

    return meta


def fetch_npm_metadata(name: str) -> PackageMetadata:
    """Fetch metadata from npm registry."""
    meta = PackageMetadata(name=name, ecosystem="node")

    # Use abbreviated metadata for speed
    resp = _safe_get(f"https://registry.npmjs.org/{name}")
    if not resp:
        return meta

    data = resp.json()

    dist_tags = data.get("dist-tags", {})
    meta.latest_version = dist_tags.get("latest", "")

    # Get latest version info
    versions = data.get("versions", {})
    latest_info = versions.get(meta.latest_version, {})

    meta.summary = latest_info.get("description", "") or data.get("description", "")
    meta.homepage = latest_info.get("homepage", "") or data.get("homepage", "")
    meta.license = latest_info.get("license", "") or ""
    if isinstance(meta.license, dict):
        meta.license = meta.license.get("type", "")

    # Maintainers
    maintainers = data.get("maintainers", [])
    meta.maintainer_count = max(1, len(maintainers))

    # Last update time
    time_data = data.get("time", {})
    if meta.latest_version and meta.latest_version in time_data:
        try:
            t = datetime.fromisoformat(time_data[meta.latest_version].replace("Z", "+00:00"))
            meta.last_updated = t
            meta.days_since_update = (datetime.now(timezone.utc) - t).days
        except (ValueError, TypeError):
            pass

    # Package size from dist
    dist = latest_info.get("dist", {})
    meta.size_bytes = dist.get("unpackedSize", 0) or dist.get("size", 0)

    # Download counts from npm API
    dl_resp = _safe_get(f"https://api.npmjs.org/downloads/point/last-week/{name}")
    if dl_resp:
        meta.weekly_downloads = dl_resp.json().get("downloads", 0)

    return meta


def fetch_metadata(name: str, ecosystem: str) -> PackageMetadata:
    """Fetch metadata for a package from the appropriate registry."""
    if ecosystem == "python":
        return fetch_pypi_metadata(name)
    elif ecosystem == "node":
        return fetch_npm_metadata(name)
    return PackageMetadata(name=name, ecosystem=ecosystem)


def fetch_all_metadata(
    deps: list,
    ecosystem: str,
    progress: bool = True,
    rate_limit_delay: float = 0.1,
) -> dict[str, PackageMetadata]:
    """Fetch metadata for all dependencies with rate limiting."""
    results = {}
    total = len(deps)
    for i, dep in enumerate(deps):
        if progress:
            pct = int((i + 1) / total * 100)
            print(f"\r  Fetching metadata: {i+1}/{total} ({pct}%) - {dep.name}", end="", flush=True)

        eco = dep.ecosystem or ecosystem
        results[dep.name] = fetch_metadata(dep.name, eco)

        if rate_limit_delay and i < total - 1:
            time.sleep(rate_limit_delay)

    if progress:
        print()  # newline after progress
    return results
