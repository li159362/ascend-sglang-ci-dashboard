"""CANN release collection from official public Ascend pages.

Official pages are JS/anti-bot protected. The collector uses the markdown
mirrors the site itself publishes (``llms-content`` product bulletins and the
historical download list), which are stable and parseable without a browser:

* ``/llms-content/support/zh/productbulletins.md`` — newest Ascend product
  announcements (CANN versions with release dates and announcement links);
* ``/llms-content/developer/download/zh/developer_download_community_result.md``
  — historical CANN software list with release dates (older stable versions).

The CANN 9.2.0 release-notes page is attempted best-effort; its anti-bot
challenge is recorded as ``blocked`` and never treated as data. A cached
snapshot in ``data/cache/docker-images/cann-snapshot.json`` is the fallback.

Stable releases determine newest / CI lag / not-in-CI. Alpha, beta and RC
releases are listed separately with a badge and excluded from those
conclusions.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any

import requests

from collector.common.timeutil import UTC

USER_AGENT = "Mozilla/5.0 (compatible; ascend-sglang-ci-dashboard/docker-images)"
CACHE_NAME = "cann-snapshot.json"
STABLE = "stable"
PRE_RELEASE_CHANNELS = ("alpha", "beta", "rc")
VERDICT_LABELS = {
    "in_ci": "in CI",
    "not_in_ci": "not in CI",
    "superseded": "superseded",
    "preview": "pre-release",
    "unknown": "unknown",
}
_BULLETIN_COMPACT_RE = re.compile(
    r"版本发布\s*(?P<product>CANN|[A-Za-z][A-Za-z0-9]*)\s*"
    r"(?P<date>\d{4}/\d{2}/\d{2})\s*(?P<title>.*?)版本发布\s*"
    r"版本号\s*(?P<version>(?:CANN\s*)?[0-9][0-9A-Za-z.\-+]*)\s*"
    r"\[了解详情\]\((?P<url>https?://[^)]+)\)",
    re.S,
)
_BULLETIN_BLOCK_RE = re.compile(
    r"版本发布\s*\n+\s*(?P<product>CANN|[A-Za-z][A-Za-z0-9]*)\s*\n+"
    r".*?版本号\s*(?:CANN\s*)?(?P<version>[0-9][0-9A-Za-z.\-+]*)\s*\n+"
    r".*?\n+\s*(?P<date>\d{4}/\d{2}/\d{2})\s*\n+\s*查看详情\s*"
    r"\[了解详情\]\((?P<url>https?://[^)]+)\)",
    re.S,
)
_DOWNLOAD_SECTION_RE = re.compile(r"(?ms)^CANN\s*$\n(?P<body>.*?)(?:^返回资源选择|\Z)")
_DOWNLOAD_PAIR_RE = re.compile(
    r"(?m)^([0-9][0-9A-Za-z.\-+]*)\n+(\d{4}/\d{2}/\d{2})$"
)
_VERSION_NUM_RE = re.compile(r"^(\d+(?:\.\d+)*)")


def normalize_version(value: str) -> str:
    text = str(value or "").strip()
    if text.upper().startswith("CANN "):
        text = text[5:].strip()
    return text


def normalize_date(value: str) -> str:
    return str(value or "").strip().replace("/", "-")


def classify_channel(version: str) -> str:
    """Return ``stable`` / ``alpha`` / ``beta`` / ``rc`` for a CANN version."""
    lowered = version.lower()
    if "alpha" in lowered:
        return "alpha"
    if "beta" in lowered:
        return "beta"
    if re.search(r"(?:^|[.\-_])rc\d*", lowered):
        return "rc"
    return STABLE


def version_key(version: str) -> tuple[int, ...]:
    """Return the numeric release key used for stable version ordering."""
    match = _VERSION_NUM_RE.match(normalize_version(version))
    if not match:
        return ()
    return tuple(int(part) for part in match.group(1).split("."))


def compare_versions(left: str, right: str) -> int:
    """Compare two stable version strings (``-1`` / ``0`` / ``1``)."""
    a = version_key(left)
    b = version_key(right)
    width = max(len(a), len(b))
    a = a + (0,) * (width - len(a))
    b = b + (0,) * (width - len(b))
    return (a > b) - (a < b)


def parse_product_bulletins(text: str) -> list[dict[str, Any]]:
    """Parse CANN announcements from the product-bulletins markdown mirror."""
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for pattern in (_BULLETIN_COMPACT_RE, _BULLETIN_BLOCK_RE):
        for match in pattern.finditer(text or ""):
            product = match.group("product").strip()
            if product != "CANN":
                continue
            version = normalize_version(match.group("version"))
            if not version or version in seen:
                continue
            seen.add(version)
            entries.append(
                {
                    "version": version,
                    "released_at": normalize_date(match.group("date")),
                    "title": " ".join(match.group("title").split()),
                    "url": match.group("url").strip(),
                    "source": "product_bulletins",
                }
            )
    return entries


def parse_download_history(text: str) -> list[dict[str, Any]]:
    """Parse CANN historical versions from the download-community markdown."""
    section_match = _DOWNLOAD_SECTION_RE.search(text or "")
    section = section_match.group("body") if section_match else ""
    entries: list[dict[str, Any]] = []
    seen: set[str] = set()
    for match in _DOWNLOAD_PAIR_RE.finditer(section):
        version = normalize_version(match.group(1))
        if not version or version in seen:
            continue
        seen.add(version)
        entries.append(
            {
                "version": version,
                "released_at": normalize_date(match.group(2)),
                "title": f"CANN {version}",
                "url": "https://www.hiascend.com/developer/download/community/result?module=cann",
                "source": "download_history",
            }
        )
    return entries


def merge_cann_entries(
    bulletin_entries: list[dict[str, Any]],
    history_entries: list[dict[str, Any]],
    *,
    now_date: date,
    history_days: int,
    ci_version: str | None,
) -> list[dict[str, Any]]:
    """Merge official entries, keep the recent window and the CI version.

    Product bulletins win over the historical download list for the same
    version (newer date and a detailed announcement link).
    """
    merged: dict[str, dict[str, Any]] = {}
    for entry in bulletin_entries:
        merged.setdefault(entry["version"], dict(entry))
    for entry in history_entries:
        existing = merged.get(entry["version"])
        if existing is None:
            merged[entry["version"]] = dict(entry)
        else:
            sources = existing.setdefault("sources", [existing["source"]])
            if entry["source"] not in sources:
                sources.append(entry["source"])
            existing["sources"] = sources
    cutoff = now_date - timedelta(days=history_days)
    kept: list[dict[str, Any]] = []
    for version, entry in merged.items():
        released = _parse_date(entry.get("released_at"))
        if not released:
            continue
        if released < cutoff and version != ci_version:
            continue
        item = dict(entry)
        if "sources" not in item:
            item["sources"] = [item["source"]]
        kept.append(item)
    kept.sort(key=lambda item: (item["released_at"], version_key(item["version"])), reverse=True)
    return kept


def build_cann_rows(
    entries: list[dict[str, Any]],
    *,
    ci_version: str | None,
    ci_tracks: list[dict[str, Any]] | None,
    release_images: list[dict[str, Any]] | None,
    release_cann: str | None,
    now_date: date,
) -> dict[str, Any]:
    """Split entries into stable/pre-release rows and derive the summary."""
    tracks = ci_tracks or []
    release_tags = release_images or []
    stable: list[dict[str, Any]] = []
    prereleases: list[dict[str, Any]] = []
    for entry in entries:
        version = entry["version"]
        channel = classify_channel(version)
        released_at = entry.get("released_at")
        released = _parse_date(released_at)
        days_since = (now_date - released).days if released else None
        track_names = [
            str(track.get("track"))
            for track in tracks
            if str(track.get("cann_version") or "") == version
        ]
        if channel != STABLE:
            verdict = "preview"
        elif not ci_version:
            verdict = "unknown"
        else:
            order = compare_versions(version, ci_version)
            verdict = "in_ci" if order == 0 else ("not_in_ci" if order > 0 else "superseded")
        if verdict == "not_in_ci":
            next_step = f"Add CANN {version} to the workflow matrix; CI currently tests CANN {ci_version}."
        elif verdict == "in_ci":
            next_step = f"CI tests this version in: {', '.join(track_names) or 'configured workflows'}."
        elif verdict == "superseded":
            next_step = f"CI tests the newer CANN {ci_version}."
        elif verdict == "preview":
            next_step = "Pre-release; excluded from newest / CI lag / not-in-CI conclusions."
        else:
            next_step = "CI CANN version is unknown."
        row = {
            "version": version,
            "channel": channel,
            "prerelease": channel != STABLE,
            "released_at": released_at,
            "days_since_release": days_since,
            "title": entry.get("title"),
            "release_url": entry.get("url"),
            "sources": entry.get("sources") or [entry.get("source")],
            "verdict": verdict,
            "verdict_label": VERDICT_LABELS.get(verdict, verdict),
            "ci_tracks": track_names,
            "nightly_image": bool(track_names),
            "release_images": (
                list(release_tags)
                if release_cann and version == release_cann and verdict in ("in_ci", "not_in_ci")
                else []
            ),
            "next_step": next_step,
        }
        if channel == STABLE:
            stable.append(row)
        else:
            prereleases.append(row)
    stable.sort(key=lambda row: (version_key(row["version"]), row["released_at"] or ""), reverse=True)
    prereleases.sort(
        key=lambda row: (version_key(row["version"]), row["released_at"] or ""), reverse=True
    )
    latest = stable[0] if stable else None
    ci_row = next((row for row in stable if row["version"] == ci_version), None)
    lag_rows = [row for row in stable if row["verdict"] == "not_in_ci"]
    ci_lag_days: int | None = None
    if latest is not None and ci_row is not None:
        latest_date = _parse_date(latest["released_at"])
        ci_date = _parse_date(ci_row["released_at"])
        if latest_date and ci_date:
            ci_lag_days = (latest_date - ci_date).days
    days_since_latest = latest["days_since_release"] if latest else None
    summary = {
        "newest": latest["version"] if latest else None,
        "newest_stable": latest["version"] if latest else None,
        "newest_tested": ci_version,
        "ci_version": ci_version,
        "ci_tracks": [
            {"track": track.get("track"), "cann_version": track.get("cann_version")}
            for track in tracks
        ],
        "latest_stable_not_in_ci": bool(
            latest and latest["verdict"] == "not_in_ci"
        ),
        "ci_lag_versions": [row["version"] for row in lag_rows],
        "ci_lag_days": ci_lag_days,
        "days_since_latest_stable": days_since_latest,
        "ci_version_age_days": ci_row["days_since_release"] if ci_row else None,
        "not_in_ci": [row["version"] for row in lag_rows],
        "superseded": [row["version"] for row in stable if row["verdict"] == "superseded"],
        "preview": [row["version"] for row in prereleases],
        "stable_count": len(stable),
        "prerelease_count": len(prereleases),
    }
    return {
        "rows": stable + prereleases,
        "stable": stable,
        "prereleases": prereleases,
        "latest_stable": latest["version"] if latest else None,
        "latest_stable_released_at": latest["released_at"] if latest else None,
        "summary": summary,
    }


def build_signals(
    rows: dict[str, Any],
    *,
    cache_mode: str = "live",
    cache_captured_at: str | None = None,
    release_list_available: bool = True,
    release_list_reason: str | None = None,
) -> list[dict[str, Any]]:
    """Build CANN section signals (never business-required judgements)."""
    signals: list[dict[str, Any]] = []
    summary = rows.get("summary") or {}
    if not release_list_available:
        signals.append(
            {
                "severity": "warning",
                "type": "cann_unavailable",
                "message": "CANN release list unavailable: "
                + (release_list_reason or "official pages could not be fetched and no cache exists.")
                + " Showing CI track facts only.",
            }
        )
    else:
        ci_version = summary.get("ci_version")
        latest = summary.get("newest_stable")
        lag = summary.get("ci_lag_versions") or []
        if latest and lag:
            latest_row = rows.get("stable", [None])[0] if rows.get("stable") else None
            url = latest_row.get("release_url") if latest_row else None
            signals.append(
                {
                    "severity": "warning",
                    "type": "ci_lag",
                    "message": (
                        f"CI tests CANN {ci_version}; the newest stable release is CANN {latest}"
                        f" (released {summary.get('days_since_latest_stable')} days ago). "
                        f"{len(lag)} stable release(s) are newer than CI: {', '.join(lag)}."
                    ),
                    "url": url,
                }
            )
        elif latest and ci_version:
            signals.append(
                {
                    "severity": "success",
                    "type": "ci_current",
                    "message": f"CI tests the newest stable CANN release ({latest}).",
                }
            )
        previews = summary.get("preview") or []
        if previews:
            signals.append(
                {
                    "severity": "info",
                    "type": "preview",
                    "message": "Pre-releases excluded from newest / CI lag / not-in-CI: "
                    + ", ".join(previews),
                }
            )
    if cache_mode in ("cache", "fresh_cache"):
        if cache_mode == "cache":
            signals.append(
                {
                    "severity": "warning",
                    "type": "stale_cache",
                    "message": "CANN release list from cached snapshot"
                    + (f" captured {cache_captured_at}" if cache_captured_at else "")
                    + "; live official pages were unavailable.",
                }
            )
        else:
            signals.append(
                {
                    "severity": "info",
                    "type": "cache",
                    "message": "CANN release list served from the local cache"
                    + (f" captured {cache_captured_at}" if cache_captured_at else "")
                    + ".",
                }
            )
    return signals


def fetch_cann_sources(
    sources: Any,
    *,
    session: requests.Session | None = None,
    timeout: float = 30.0,
) -> dict[str, Any]:
    """Fetch the official CANN pages best-effort and classify each source."""
    http = session if session is not None else requests.Session()
    headers = {"User-Agent": USER_AGENT, "Accept": "*/*"}
    targets = (
        ("bulletins_md", sources.bulletins_md),
        ("download_md", sources.download_md),
        ("release_notes", sources.release_notes),
        ("compatibility", sources.compatibility),
    )
    result: dict[str, Any] = {"texts": {}, "sources": []}
    for name, url in targets:
        status, text, note = _fetch_text(http, url, headers=headers, timeout=timeout)
        entry: dict[str, Any] = {"name": name, "url": url, "status": status, "note": note}
        result["sources"].append(entry)
        if text is not None:
            result["texts"][name] = text
    return result


def _fetch_text(
    http: Any, url: str, *, headers: dict[str, str], timeout: float
) -> tuple[str, str | None, str | None]:
    try:
        response = http.get(url, headers=headers, timeout=timeout)
    except Exception as exc:  # noqa: BLE001 - recorded as a source failure
        return "failed", None, f"{type(exc).__name__}: {str(exc)[:160]}"
    text = getattr(response, "text", "") or ""
    status_code = getattr(response, "status_code", None)
    if status_code != 200:
        return "failed", None, f"HTTP {status_code}"
    if _is_antibot(text):
        return "blocked", None, "anti-bot challenge page (JS/cookie required)"
    if not text.strip():
        return "empty", None, "empty response"
    return "ok", text, None


def _is_antibot(text: str) -> bool:
    lowered = text.lower()
    return (
        "huaweicloudwaf" in lowered
        or "please enable javascript" in lowered
        or "open_cookie" in lowered
    )


def cache_path(data_dir: str | Path) -> Path:
    return Path(data_dir) / "cache" / "docker-images" / CACHE_NAME


def load_cache(data_dir: str | Path | None) -> dict[str, Any] | None:
    if data_dir is None:
        return None
    path = cache_path(data_dir)
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or not isinstance(data.get("entries"), list):
        return None
    return data


def save_cache(
    data_dir: str | Path | None,
    entries: list[dict[str, Any]],
    *,
    captured_at: datetime | None = None,
    sources: list[dict[str, Any]] | None = None,
) -> bool:
    if data_dir is None:
        return False
    path = cache_path(data_dir)
    payload = {
        "captured_at": (captured_at or datetime.now(UTC)).astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "entries": entries,
        "sources": sources or [],
    }
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(".json.tmp")
        tmp.write_text(json.dumps(payload, ensure_ascii=False, indent=1), encoding="utf-8")
        tmp.replace(path)
        return True
    except OSError:
        return False


def parse_sources(
    docs: dict[str, Any],
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Return ``(entries, source_statuses)`` from fetched official pages."""
    texts = docs.get("texts") or {}
    statuses = {entry.get("name"): entry for entry in docs.get("sources") or []}
    entries: list[dict[str, Any]] = []
    bulletins = parse_product_bulletins(texts.get("bulletins_md", ""))
    history = parse_download_history(texts.get("download_md", ""))
    entries = bulletins + [entry for entry in history if entry["version"] not in {b["version"] for b in bulletins}]
    statuses_out: list[dict[str, Any]] = []
    for name in ("bulletins_md", "download_md", "release_notes", "compatibility"):
        entry = statuses.get(name) or {"name": name, "status": "not_fetched"}
        statuses_out.append(entry)
    return entries, statuses_out


def _parse_date(value: Any) -> date | None:
    text = str(value or "").strip()
    if not text:
        return None
    try:
        return date.fromisoformat(text[:10])
    except ValueError:
        return None
