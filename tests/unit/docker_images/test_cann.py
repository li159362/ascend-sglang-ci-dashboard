"""CANN parsing, merge, rows and cache tests (official-page fixtures)."""

from __future__ import annotations

from datetime import date, datetime
from pathlib import Path

import pytest

from collector.common.timeutil import parse_utc
from collector.docker_images import cann
from tests.unit.docker_images.support import FakeCannSession, fixture_text

NOW_DATE = date(2026, 12, 30)
NOW = parse_utc("2026-12-30T09:40:00Z")


def bulletins() -> list[dict]:
    return cann.parse_product_bulletins(fixture_text("cann-bulletins.md"))


def history() -> list[dict]:
    return cann.parse_download_history(fixture_text("cann-download.md"))


def merged() -> list[dict]:
    return cann.merge_cann_entries(
        bulletins(), history(), now_date=NOW_DATE, history_days=365, ci_version="9.2.0"
    )


def rows() -> dict:
    return cann.build_cann_rows(
        merged(),
        ci_version="9.2.0",
        ci_tracks=[
            {"track": "nightly", "cann_version": "9.2.0"},
            {"track": "release", "cann_version": "9.2.0"},
        ],
        release_images=[
            {"tag": "v1.0.1-cann9.2.0-a3", "release": "v1.0.1", "device": "a3"},
            {"tag": "v1.0.1-cann9.2.0-950", "release": "v1.0.1", "device": "950"},
        ],
        release_cann="9.2.0",
        now_date=NOW_DATE,
    )


def test_parse_product_bulletins_real_fixture() -> None:
    entries = bulletins()
    by_version = {entry["version"]: entry for entry in entries}
    assert set(by_version) == {
        "9.2.5",
        "9.3.0-beta.2",
        "9.2.2",
        "9.3.0-beta.1",
        "9.2.1",
        "9.2.0",
        "9.2.0-beta.2",
        "9.1.1",
    }
    assert by_version["9.2.5"]["released_at"] == "2026-12-15"
    assert by_version["9.2.5"]["url"] == "https://www.hiascend.com/productbulletins/detail/838"
    assert by_version["9.2.0"]["released_at"] == "2026-10-17"
    assert by_version["9.2.0"]["url"] == "https://www.hiascend.com/productbulletins/detail/830"
    assert by_version["9.3.0-beta.2"]["released_at"] == "2026-12-07"
    assert by_version["9.2.0-beta.2"]["released_at"] == "2026-09-01"
    assert by_version["9.1.1"]["released_at"] == "2026-09-01"
    # Non-CANN announcements (MindSpeed / MindStudio) are ignored.
    assert all("Mind" not in entry["title"] for entry in entries)
    assert all(entry["source"] == "product_bulletins" for entry in entries)


def test_parse_download_history_real_fixture() -> None:
    entries = history()
    by_version = {entry["version"]: entry for entry in entries}
    assert by_version["9.1.0"]["released_at"] == "2026-07-31"
    assert by_version["9.0.1"]["released_at"] == "2026-07-02"
    assert by_version["8.5.1"]["released_at"] == "2026-02-24"
    assert by_version["8.5.0"]["released_at"] == "2026-01-16"
    assert by_version["8.3.RC2"]["released_at"] == "2025-11-20"
    assert "8.0.0.beta1" in by_version
    # MindIE/PyTorch sections are outside the CANN section.
    assert "3.1.0" not in by_version and "26.1.1" not in by_version
    assert all(entry["source"] == "download_history" for entry in entries)


def test_classify_channel_and_version_order() -> None:
    assert cann.classify_channel("9.2.5") == "stable"
    assert cann.classify_channel("9.2.0-beta.2") == "beta"
    assert cann.classify_channel("9.3.0-alpha.1") == "alpha"
    assert cann.classify_channel("8.3.RC2") == "rc"
    assert cann.compare_versions("9.2.5", "9.2.0") > 0
    assert cann.compare_versions("9.1.1", "9.2.0") < 0
    assert cann.compare_versions("9.2", "9.2.0") == 0
    assert cann.version_key("9.2.0-beta.2") == (9, 2, 0)


def test_merge_keeps_recent_window_and_ci_version() -> None:
    entries = {entry["version"]: entry for entry in merged()}
    assert "9.2.5" in entries and "9.2.0" in entries and "9.1.0" in entries
    assert "8.5.0" in entries  # 2026-01-16 is within 365 days of 2026-12-30
    assert "8.3.RC2" not in entries  # 2025-11-20 is older than the window
    assert "8.0.0.beta1" not in entries
    assert "9.2.0-beta.2" in entries
    # Product bulletins win for 9.2.0 (announcement link/date).
    assert entries["9.2.0"]["source"] == "product_bulletins"
    # The CI version is kept even when outside the window.
    old_ci = cann.merge_cann_entries(
        [], history(), now_date=NOW_DATE, history_days=1, ci_version="8.5.0"
    )
    assert [entry["version"] for entry in old_ci] == ["8.5.0"]
    # History-only entries keep the download page link.
    assert entries["9.1.0"]["source"] == "download_history"
    assert "module=cann" in entries["9.1.0"]["url"]


def test_build_cann_rows_summary_and_verdicts() -> None:
    data = rows()
    stable = {row["version"]: row for row in data["stable"]}
    prereleases = {row["version"]: row for row in data["prereleases"]}
    assert list(stable)[:4] == ["9.2.5", "9.2.2", "9.2.1", "9.2.0"]
    assert set(prereleases) == {"9.3.0-beta.2", "9.3.0-beta.1", "9.2.0-beta.2"}
    assert stable["9.2.5"]["verdict"] == "not_in_ci"
    assert stable["9.2.2"]["verdict"] == "not_in_ci"
    assert stable["9.2.1"]["verdict"] == "not_in_ci"
    assert stable["9.2.0"]["verdict"] == "in_ci"
    assert stable["9.2.0"]["ci_tracks"] == ["nightly", "release"]
    assert stable["9.2.0"]["nightly_image"] is True
    assert [item["tag"] for item in stable["9.2.0"]["release_images"]] == [
        "v1.0.1-cann9.2.0-a3",
        "v1.0.1-cann9.2.0-950",
    ]
    assert stable["9.2.5"]["release_images"] == []
    assert stable["9.1.1"]["verdict"] == "superseded"
    assert stable["8.5.0"]["verdict"] == "superseded"
    for row in prereleases.values():
        assert row["verdict"] == "preview"
        assert row["prerelease"] is True
        assert row["verdict_label"] == "pre-release"
        assert row["nightly_image"] is False
        assert row["release_images"] == []
    summary = data["summary"]
    assert summary["newest"] == "9.2.5"
    assert summary["newest_stable"] == "9.2.5"
    assert summary["newest_tested"] == "9.2.0"
    assert summary["ci_version"] == "9.2.0"
    assert summary["ci_lag_versions"] == ["9.2.5", "9.2.2", "9.2.1"]
    assert summary["ci_lag_days"] == 59
    assert summary["days_since_latest_stable"] == 15
    assert summary["ci_version_age_days"] == 74
    assert summary["latest_stable_not_in_ci"] is True
    assert summary["not_in_ci"] == ["9.2.5", "9.2.2", "9.2.1"]
    assert summary["preview"] == ["9.3.0-beta.2", "9.3.0-beta.1", "9.2.0-beta.2"]
    assert "9.2.5" not in summary["superseded"]
    assert data["latest_stable"] == "9.2.5"
    assert data["latest_stable_released_at"] == "2026-12-15"
    # Beta/alpha/RC rows never enter not-in-CI or the lag list.
    assert "9.3.0-beta.2" not in summary["not_in_ci"]
    assert "9.3.0-beta.2" not in summary["ci_lag_versions"]
    assert all(not row["prerelease"] for row in data["stable"])


def test_build_cann_rows_when_ci_tracks_latest_stable() -> None:
    data = cann.build_cann_rows(
        merged(),
        ci_version="9.2.5",
        ci_tracks=[{"track": "nightly", "cann_version": "9.2.5"}],
        release_images=[],
        release_cann="9.2.5",
        now_date=NOW_DATE,
    )
    summary = data["summary"]
    assert summary["ci_lag_versions"] == []
    assert summary["ci_lag_days"] == 0
    assert summary["latest_stable_not_in_ci"] is False
    assert data["stable"][0]["verdict"] == "in_ci"
    signals = cann.build_signals(data)
    assert {signal["type"] for signal in signals} == {"ci_current", "preview"}


def test_build_cann_rows_without_ci_version_marks_unknown() -> None:
    data = cann.build_cann_rows(
        merged(),
        ci_version=None,
        ci_tracks=[],
        release_images=[],
        release_cann=None,
        now_date=NOW_DATE,
    )
    assert all(row["verdict"] == "unknown" for row in data["stable"])
    assert data["summary"]["ci_version"] is None
    assert data["summary"]["ci_lag_days"] is None


def test_build_signals_cover_lag_preview_cache_and_unavailable() -> None:
    live = cann.build_signals(rows(), cache_mode="live", release_list_available=True)
    assert live[0]["type"] == "ci_lag" and live[0]["severity"] == "warning"
    assert "9.2.5" in live[0]["message"] and "9.2.2" in live[0]["message"]
    assert live[0]["url"] == "https://www.hiascend.com/productbulletins/detail/838"
    assert any(signal["type"] == "preview" and signal["severity"] == "info" for signal in live)

    stale = cann.build_signals(
        rows(),
        cache_mode="cache",
        cache_captured_at="2026-12-30T03:00:00Z",
        release_list_available=True,
    )
    assert any(signal["type"] == "stale_cache" and signal["severity"] == "warning" for signal in stale)

    fresh = cann.build_signals(
        rows(),
        cache_mode="fresh_cache",
        cache_captured_at="2026-12-30T09:00:00Z",
        release_list_available=True,
    )
    assert any(signal["type"] == "cache" and signal["severity"] == "info" for signal in fresh)

    unavailable = cann.build_signals(
        {"summary": {}, "stable": [], "prereleases": []},
        cache_mode="none",
        release_list_available=False,
        release_list_reason="no cache",
    )
    assert unavailable == [
        {
            "severity": "warning",
            "type": "cann_unavailable",
            "message": "CANN release list unavailable: no cache Showing CI track facts only.",
        }
    ]


def test_fetch_cann_sources_and_parse_sources() -> None:
    session = FakeCannSession()
    cfg = __import__("collector.docker_images.config", fromlist=["load_config"]).load_config(
        Path(__file__).resolve().parents[3] / "config" / "docker_images.yml"
    )
    docs = cann.fetch_cann_sources(cfg.cann.sources, session=session)
    statuses = {entry["name"]: entry for entry in docs["sources"]}
    assert list(statuses) == ["bulletins_md", "download_md", "release_notes", "compatibility"]
    assert statuses["bulletins_md"]["status"] == "ok"
    assert statuses["download_md"]["status"] == "ok"
    # The release-notes page is anti-bot protected: recorded honestly as blocked.
    assert statuses["release_notes"]["status"] == "blocked"
    assert "anti-bot" in statuses["release_notes"]["note"]
    assert statuses["compatibility"]["status"] == "ok"
    assert "bulletins_md" in docs["texts"] and "download_md" in docs["texts"]
    assert "release_notes" not in docs["texts"]
    entries, source_status = cann.parse_sources(docs)
    assert {entry["version"] for entry in entries} >= {"9.2.5", "9.2.0", "9.1.0"}
    assert len(source_status) == 4

    failed = cann.fetch_cann_sources(cfg.cann.sources, session=FakeCannSession(fail={"bulletins", "download"}))
    failed_statuses = {entry["name"]: entry["status"] for entry in failed["sources"]}
    assert failed_statuses["bulletins_md"] == "failed"
    assert failed_statuses["download_md"] == "failed"
    empty, _ = cann.parse_sources(failed)
    assert empty == []


def test_cache_roundtrip_and_corrupt_cache(tmp_path: Path) -> None:
    entries = merged()
    sources = [{"name": "bulletins_md", "url": "https://x.test/a", "status": "ok", "note": None}]
    assert cann.save_cache(tmp_path, entries, captured_at=NOW, sources=sources) is True
    loaded = cann.load_cache(tmp_path)
    assert loaded is not None
    assert loaded["captured_at"] == "2026-12-30T09:40:00Z"
    assert loaded["entries"] == entries
    assert loaded["sources"] == sources
    assert cann.load_cache(tmp_path / "missing") is None
    path = cann.cache_path(tmp_path)
    path.write_text("{not json", encoding="utf-8")
    assert cann.load_cache(tmp_path) is None
    path.write_text('{"captured_at": "x", "entries": "nope"}', encoding="utf-8")
    assert cann.load_cache(tmp_path) is None
    assert cann.save_cache(None, entries) is False


def test_build_cann_rows_ignores_alpha_beta_in_latest_and_lag() -> None:
    # Insert a beta newer than every stable release: it must not become newest/lag.
    entries = [
        {"version": "9.4.0-beta.1", "released_at": "2026-12-29", "title": "CANN 9.4.0-beta.1", "url": "https://x.test/beta", "source": "product_bulletins"},
        {"version": "9.2.5", "released_at": "2026-12-15", "title": "CANN 9.2.5", "url": "https://x.test/stable", "source": "product_bulletins"},
        {"version": "9.2.0", "released_at": "2026-10-17", "title": "CANN 9.2.0", "url": "https://x.test/920", "source": "product_bulletins"},
    ]
    data = cann.build_cann_rows(
        entries,
        ci_version="9.2.0",
        ci_tracks=[{"track": "nightly", "cann_version": "9.2.0"}],
        release_images=[],
        release_cann="9.2.0",
        now_date=NOW_DATE,
    )
    assert data["latest_stable"] == "9.2.5"
    assert data["summary"]["newest"] == "9.2.5"
    assert data["summary"]["ci_lag_versions"] == ["9.2.5"]
    assert data["summary"]["preview"] == ["9.4.0-beta.1"]
    assert [row["version"] for row in data["prereleases"]] == ["9.4.0-beta.1"]
