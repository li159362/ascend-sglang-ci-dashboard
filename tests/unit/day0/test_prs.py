"""Day-0 NPU PR attribution tests (label:npu + title aliases, 1y merged+open)."""

from __future__ import annotations

from pathlib import Path

import pytest

from collector.day0.config import load_config
from collector.day0.prs import (
    PRS_SOURCE,
    PRS_WARNING_CODE,
    build_prs_block,
    load_prs_snapshot,
    match_pr_title,
    normalize_title,
)
from tests.unit.day0.support import (
    REAL_CONFIG_PATH,
    pr_item,
    write_prs_snapshot,
)

ALL_KEYS = [
    "deepseek-v4-flash",
    "deepseek-v4-pro",
    "deepseek-v4.1-flash",
    "glm-5.3",
    "glm-5.3-flash",
    "glm-5-top64-pruned",
    "glm-5.2",
    "kimi-k3",
    "qwen3.6-27b",
    "qwen3.6-35b-a3b",
    "qwen3.5-397b",
    "qwen3-8b",
    "moonshotai-moonlight-16b-a3b",
]


@pytest.fixture(scope="module")
def models():
    config = load_config(REAL_CONFIG_PATH)
    assert [m["key"] for m in config.models] == ALL_KEYS
    return {m["key"]: m for m in config.models}


def matches(title: str, models) -> dict[str, dict[str, str]]:
    out: dict[str, dict[str, str]] = {}
    for key, model in models.items():
        result = match_pr_title(title, model)
        if result:
            out[key] = result
    return out


def test_normalize_title_separators_case_and_slash():
    assert normalize_title("GLM_5.3 Flash") == ["glm", "5", "3", "flash"]
    assert normalize_title("glm-5.3-flash") == ["glm", "5", "3", "flash"]
    assert normalize_title("DeepSeek-V4.1") == ["deepseek", "v4", "1"]
    assert normalize_title("Qwen3-8B") == ["qwen3", "8b"]
    assert normalize_title("Qwen3.5/Qwen3.6") == ["qwen3", "5", "/", "qwen3", "6"]
    assert normalize_title("Qwen3.5/3.6") == ["qwen3", "5", "/", "3", "6"]
    assert normalize_title("kimi_k3.1: fix") == ["kimi", "k3", "1", "fix"]
    assert normalize_title("") == []
    assert normalize_title("[NPU] DeepSeek-V4 Flash") == ["npu", "deepseek", "v4", "flash"]


def test_deepseek_base_variant_and_v41_isolation(models):
    # base-only DeepSeek-V4 counts for both Flash and Pro, marked base.
    got = matches("[Feat] [NPU] deepseek-v4: Support BF16 rollouts on Ascend 950", models)
    assert got == {
        "deepseek-v4-flash": {"match": "base", "matched_alias": "deepseek-v4"},
        "deepseek-v4-pro": {"match": "base", "matched_alias": "deepseek-v4"},
    }
    assert matches("[Perf] [Ascend] dsv4: Reduce memory use", models) == {
        "deepseek-v4-flash": {"match": "base", "matched_alias": "dsv4"},
        "deepseek-v4-pro": {"match": "base", "matched_alias": "dsv4"},
    }
    # variant-specific titles match only that variant.
    assert matches("[Test] [NPU] deepseek_v4_flash: Keep W8A8 16P GPQA", models) == {
        "deepseek-v4-flash": {"match": "variant", "matched_alias": "deepseek-v4 + flash"}
    }
    assert matches("[Test] [NPU] test: Lower the DSV4-Pro W4A8 GSP input", models) == {
        "deepseek-v4-pro": {"match": "variant", "matched_alias": "dsv4 + pro"}
    }
    assert matches("[CI] [NPU] test: Require Mooncake for the DSV4-Flash 0731 W8A8 case", models) == {
        "deepseek-v4-flash": {"match": "variant", "matched_alias": "dsv4 + flash"}
    }
    # V4.1 must not match plain V4/deepseek-v4 (and vice versa).
    for title, alias in (
        ("[Feat] [NPU] deepseek-v4.1: Support interleaved prefill context parallelism", "deepseek-v4.1"),
        ("[Test] [NPU] dsv4.1: Cover SWA prefix tails", "dsv4.1"),
        ("[Fix] [NPU] dsv41: Size A3 graph metadata buffers", "dsv41"),
        ("[Perf] [NPU] attention: Capture DeepSeek V4.1 DSpark verify metadata", "deepseek-v4.1"),
        ("[Feat] [NPU] attention V4.1: support", "v4.1"),
    ):
        got = matches(title, models)
        assert got == {"deepseek-v4.1-flash": {"match": "base", "matched_alias": alias}}, title
    assert matches("DeepSeek-V4.1: plain version does not match V4", models) == {
        "deepseek-v4.1-flash": {"match": "base", "matched_alias": "deepseek-v4.1"}
    }
    # "DeepSeek V4 1P1D" is still V4 base (1P1D is not a numeric version continuation).
    assert matches("[Fix] [NPU] DeepSeek V4 1P1D issue", models) == {
        "deepseek-v4-flash": {"match": "base", "matched_alias": "deepseek-v4"},
        "deepseek-v4-pro": {"match": "base", "matched_alias": "deepseek-v4"},
    }
    assert matches("[Doc] [NPU] DeepSeek-V3.2 guide", models) == {}


def test_glm_flash_boundary_and_base_explicit(models):
    assert matches("[Test] [NPU] test: Enable HiSparse for GLM-5.3 PCP accuracy case", models) == {
        "glm-5.3": {"match": "base", "matched_alias": "glm-5.3"}
    }
    assert matches("[Test] [NPU] glm5.3: align the 32P 128k perf case", models) == {
        "glm-5.3": {"match": "base", "matched_alias": "glm5.3"}
    }
    # Flash-only title must NOT count for GLM-5.3 base.
    assert matches("[Feat] [NPU] GLM-5.3-Flash: Add model support", models) == {
        "glm-5.3-flash": {"match": "variant", "matched_alias": "glm-5.3-flash"}
    }
    assert matches("[Test] [NPU] glm5.3-flash: drop TORCH_TRANSFER_TO_NPU", models) == {
        "glm-5.3-flash": {"match": "variant", "matched_alias": "glm5.3-flash"}
    }
    assert matches("GLM_5_3_FLASH: separators", models) == {
        "glm-5.3-flash": {"match": "variant", "matched_alias": "glm-5.3-flash"}
    }
    # Titles naming both count for both.
    both = "[Test] [NPU] glm5.3: update the GLM-5.3 and GLM-5.3-Flash NPU test cases"
    assert matches(both, models) == {
        "glm-5.3": {"match": "base", "matched_alias": "glm-5.3"},
        "glm-5.3-flash": {"match": "variant", "matched_alias": "glm-5.3-flash"},
    }
    both2 = "GLM-5.3 and GLM-5.3-Flash both need coverage"
    assert set(matches(both2, models)) == {"glm-5.3", "glm-5.3-flash"}
    # Separate models / hidden models.
    assert matches("[Feat] [NPU] DSpark: GLM-5.2 support", models) == {
        "glm-5.2": {"match": "base", "matched_alias": "glm-5.2"}
    }
    assert matches("[Feat] [NPU] GLM-5.4 support", models) == {}
    assert matches("GLM-5 Top64 pruned accuracy", models) == {
        "glm-5-top64-pruned": {"match": "base", "matched_alias": "glm-5-top64"}
    }
    assert matches("[CI] [NPU] top64: standalone", models) == {}
    assert matches("GLM5_Top64: separators", models) == {
        "glm-5-top64-pruned": {"match": "base", "matched_alias": "glm5-top64"}
    }


def test_kimi_moonlight_and_context_alias(models):
    assert matches("[CI] [NPU] kimi_k3: Use pod-local triton cache", models) == {
        "kimi-k3": {"match": "base", "matched_alias": "kimi-k3"}
    }
    assert matches("[Feat] [NPU] dcp: Support Kimi K3.1", models) == {
        "kimi-k3": {"match": "base", "matched_alias": "kimi-k3.1"}
    }
    assert matches("[Feat] [NPU] kimi-k3.1: Support DSA cache layer splitting", models) == {
        "kimi-k3": {"match": "base", "matched_alias": "kimi-k3.1"}
    }
    assert matches("[Feat] kimi: Support K3.1 indexer replay", models) == {
        "kimi-k3": {"match": "base", "matched_alias": "k3.1"}
    }
    # k3.1 without Kimi context must not match a bare k3.1 title.
    assert matches("[Fix] k3.1: standalone", models) == {}
    # Kimi-K3.1-Pro is mapped to Kimi-K3 for now (no hidden extra row).
    assert matches("[Feat] [NPU] Kimi-K3.1-Pro: something", models) == {
        "kimi-k3": {"match": "base", "matched_alias": "kimi-k3.1"}
    }
    assert matches("[Test] [NPU] Moonlight GSM8K baseline", models) == {
        "moonshotai-moonlight-16b-a3b": {"match": "base", "matched_alias": "moonlight"}
    }
    assert matches("MoonshotAI Moonlight-16B-A3B deployment", models) == {
        "moonshotai-moonlight-16b-a3b": {"match": "base", "matched_alias": "moonlight-16b-a3b"}
    }
    assert matches("Moonshot alone is not an alias", models) == {}


def test_qwen36_base_only_variants_and_siblings(models):
    assert matches("[Test] [NPU] qwen3.6-27b: update GPQA sampling config", models) == {
        "qwen3.6-27b": {"match": "variant", "matched_alias": "qwen3.6 + 27b"}
    }
    assert matches("[Feat] [NPU] Quant: support Qwen3.6-35B-A3B-FP8", models) == {
        "qwen3.6-35b-a3b": {"match": "variant", "matched_alias": "qwen3.6 + 35b-a3b"}
    }
    assert matches("[Fix] [NPU] qwen3.6-35b: shorter variant", models) == {
        "qwen3.6-35b-a3b": {"match": "variant", "matched_alias": "qwen3.6 + 35b"}
    }
    # Base-only title counts for both Qwen3.6 rows (marked base).
    base = matches("[NPU] accuracy: Add A5 cases for DeepSeek-V3.1-Terminus and Qwen3.6", models)
    assert base == {
        "qwen3.6-27b": {"match": "base", "matched_alias": "qwen3.6"},
        "qwen3.6-35b-a3b": {"match": "base", "matched_alias": "qwen3.6"},
    }
    # Explicit both variants => both, each variant-specific.
    both = matches("Fix GLM4-7B-Flash, tune Qwen3.6-27B/35B performance and Kimi-K3", models)
    assert both == {
        "kimi-k3": {"match": "base", "matched_alias": "kimi-k3"},
        "qwen3.6-27b": {"match": "variant", "matched_alias": "qwen3.6 + 27b"},
        "qwen3.6-35b-a3b": {"match": "variant", "matched_alias": "qwen3.6 + 35b"},
    }
    # Separator/case equivalents.
    assert matches("Qwen3_6_27B: fix", models) == {
        "qwen3.6-27b": {"match": "variant", "matched_alias": "qwen3.6 + 27b"}
    }
    # Qwen3.8 / hidden families never match Qwen3.6.
    assert matches("[Perf] [NPU] qwen3.8-flash-next: Optimize sparse attention", models) == {}
    assert matches("Qwen4-35B-A3B: hidden", models) == {}
    assert matches("Qwen3.6-27B and Qwen3.6-35B-A3B both", models) == {
        "qwen3.6-27b": {"match": "variant", "matched_alias": "qwen3.6 + 27b"},
        "qwen3.6-35b-a3b": {"match": "variant", "matched_alias": "qwen3.6 + 35b-a3b"},
    }


def test_qwen35_dual_list_and_qwen38_not_qwen38(models):
    for title in (
        "[NPU] Support chunk prefill for Qwen3.5/Qwen3.6 models",
        "qwen3.5/3.6: chunk prefill",
    ):
        got = matches(title, models)
        assert got == {
            "qwen3.5-397b": {"match": "base", "matched_alias": "qwen3.5/qwen3.6" if "Qwen3.6" in title else "qwen3.5/3.6"},
            "qwen3.6-27b": {"match": "base", "matched_alias": "qwen3.5/qwen3.6" if "Qwen3.6" in title else "qwen3.5/3.6"},
            "qwen3.6-35b-a3b": {"match": "base", "matched_alias": "qwen3.5/qwen3.6" if "Qwen3.6" in title else "qwen3.5/3.6"},
        }, title
    assert matches("[Fix] [NPU] qwen3.5: Fix dense serving on Ascend 950", models) == {
        "qwen3.5-397b": {"match": "base", "matched_alias": "qwen3.5"}
    }
    assert matches("[NPU] Remove top_p from Qwen3.5-397B-A17B perf test", models) == {
        "qwen3.5-397b": {"match": "base", "matched_alias": "qwen3.5"}
    }
    # Qwen3.5/Qwen3.8 matches Qwen3.5 only; Qwen3.8 has no row.
    assert matches("[Feature] runtime: Enable Qwen3.5/Qwen3.8 full-attention loops", models) == {
        "qwen3.5-397b": {"match": "base", "matched_alias": "qwen3.5"}
    }
    assert matches("[Perf] Qwen3.8-27B: hidden", models) == {}


def test_qwen3_8b_does_not_match_32b_diffusion_or_vl(models):
    assert matches("[NPU]qwen3-8b and 32b md bugfix", models) == {
        "qwen3-8b": {"match": "base", "matched_alias": "qwen3-8b"}
    }
    assert matches("[NPU]add Qwen3-32b and Qwen3-8b low latency md", models) == {
        "qwen3-8b": {"match": "base", "matched_alias": "qwen3-8b"}
    }
    assert matches("Qwen3_8B: separator", models) == {
        "qwen3-8b": {"match": "base", "matched_alias": "qwen3-8b"}
    }
    assert matches("Qwen3 8B: space", models) == {
        "qwen3-8b": {"match": "base", "matched_alias": "qwen3-8b"}
    }
    for title in (
        "[NPU] Qwen3-32B: fix",
        "[Feat] [NPU] diffusion: Support Qwen-Image 2.1 and Turbo on Ascend",
        "Qwen3-VL-8B support",
        "Qwen3.8-27B support",
        "Wan2.2 T2V: diffusion",
    ):
        assert matches(title, models) == {}, title


def test_hidden_and_diffusion_titles_leak_into_no_row(models):
    for title in (
        "[Feat] [NPU] GLM-5.4 support",
        "[Perf] [NPU] qwen3.8-flash-next: Optimize sparse attention",
        "[Feat] [NPU] Qwen4: support",
        "[Feat] [NPU] MiniMax-M3: support",
        "[Feat] [NPU] Hy3 preview: support",
        "[Feat] [NPU] FLUX.2 Dev on Ascend",
        "[Feat] [NPU] Qwen-Image Edit",
        "[Doc] [NPU] DeepSeek-V3.2 guide",
        "[CI] [NPU] top64: standalone",
    ):
        assert matches(title, models) == {}, title


def test_multi_model_titles_count_each_matched_model(models):
    got = matches("DeepSeek-V4.1 and GLM-5.3-Flash and Qwen3.5: fixes", models)
    assert got == {
        "deepseek-v4.1-flash": {"match": "base", "matched_alias": "deepseek-v4.1"},
        "glm-5.3-flash": {"match": "variant", "matched_alias": "glm-5.3-flash"},
        "qwen3.5-397b": {"match": "base", "matched_alias": "qwen3.5"},
    }
    got = matches("GLM-5.3 and Kimi-K3.1 and Moonlight", models)
    assert set(got) == {"glm-5.3", "kimi-k3", "moonshotai-moonlight-16b-a3b"}


def test_revert_and_day0_flag(models):
    assert match_pr_title('Revert "[NPU] GLM-5.3-Flash: Add model support"', models["glm-5.3-flash"]) == {
        "match": "variant",
        "matched_alias": "glm-5.3-flash",
    }
    # revert only changes the item flag, never attribution.
    snapshot = {
        "merged": [
            pr_item(1, 'Revert "[NPU] GLM-5.3-Flash: Add model support"'),
            pr_item(2, "[Feat] [NPU] GLM-5.3-Flash: Add model support", merged_at="2026-12-19T10:00:00Z"),
        ],
        "open": [],
        "window_start": "2025-12-26",
        "window_end": "2026-12-25",
    }
    block, field = build_prs_block(models["glm-5.3-flash"], snapshot)
    assert field == "confirmed"
    assert (block["merged"], block["open"], block["total"]) == (2, 0, 2)
    assert [i["revert"] for i in block["items"]] == [True, False]
    assert all("day0" not in item for item in block["items"])
    # day0 title flag is skipped: model aliases still count; no day0 field/metric.
    assert matches("Day 0: GLM-5.3 readiness", models) == {
        "glm-5.3": {"match": "base", "matched_alias": "glm-5.3"}
    }
    block, _ = build_prs_block(models["glm-5.3"], snapshot)
    assert "day0" not in block
    assert "denominator" not in block


def test_build_prs_block_aggregation_labels_and_dedupe(models):
    snapshot = {
        "merged": [
            pr_item(10, "[Feat] [NPU] deepseek-v4: base", labels=["deepseek"], merged_at="2026-12-20T10:00:00Z"),
            pr_item(11, 'Revert "[NPU] GLM-5.3: fix"', merged_at="2026-12-18T10:00:00Z"),
            pr_item(12, "[Feat] [NPU] GLM-5.3-Flash: fix", merged_at="2026-12-19T10:00:00Z"),
        ],
        "open": [
            pr_item(20, "[Perf] [NPU] dsv41: open", state="open", created_at="2026-12-22T10:00:00Z"),
            pr_item(10, "[Feat] [NPU] deepseek-v4: duplicate open row", state="open", created_at="2026-12-21T10:00:00Z"),
        ],
        "window_start": "2025-12-26",
        "window_end": "2026-12-25",
        "generated_at": "2026-12-25T02:51:28Z",
    }
    ds = build_prs_block(models["deepseek-v4-flash"], snapshot)[0]
    assert (ds["merged"], ds["open"], ds["total"]) == (1, 0, 1)
    assert ds["items"][0]["number"] == 10 and ds["items"][0]["state"] == "merged"
    assert ds["items"][0]["match"] == "base"
    # Labels are ignored: PR 10 has only the deepseek label in the snapshot arrays
    # and still counts; snapshot membership is the identity.
    assert ds["items"][0]["matched_alias"] == "deepseek-v4"
    assert "labels" not in ds["items"][0]
    assert "criteria" not in ds["items"][0]
    ds41 = build_prs_block(models["deepseek-v4.1-flash"], snapshot)[0]
    assert (ds41["merged"], ds41["open"], ds41["total"]) == (0, 1, 1)
    assert ds41["items"][0]["number"] == 20 and ds41["items"][0]["state"] == "open"
    assert ds41["items"][0]["merged_at"] is None
    glm = build_prs_block(models["glm-5.3"], snapshot)[0]
    assert (glm["merged"], glm["open"], glm["total"]) == (1, 0, 1)
    assert glm["items"][0]["number"] == 11 and glm["items"][0]["revert"] is True
    glm_flash = build_prs_block(models["glm-5.3-flash"], snapshot)[0]
    assert (glm_flash["merged"], glm_flash["open"], glm_flash["total"]) == (1, 0, 1)
    assert glm_flash["items"][0]["number"] == 12
    # Unknown labels/title tags never create attribution on their own.
    labels_only = {
        "merged": [pr_item(30, "[NPU] deepseek: title has deepseek label but no v4 alias", labels=["deepseek", "npu"])],
        "open": [],
        "window_start": "2025-12-26",
        "window_end": "2026-12-25",
    }
    for key, item in models.items():
        block = build_prs_block(item, labels_only)[0]
        assert block["total"] == 0, key
        assert block["items"] == []
        assert block["available"] is True and block["pending"] is False


def test_unconfigured_model_is_pending_not_zero():
    model = {"key": "demo", "name": "Demo", "family": "Demo"}
    snapshot = {
        "merged": [pr_item(1, "[NPU] demo: fix")],
        "open": [],
        "window_start": "2025-12-26",
        "window_end": "2026-12-25",
    }
    block, field = build_prs_block(model, snapshot)
    assert field == "pending"
    assert block["available"] is True and block["pending"] is True
    assert block["total"] is None and block["merged"] is None and block["open"] is None
    assert block["items"] == []
    assert block["note"] == "PR title aliases are not configured for this model"
    block_missing, field_missing = build_prs_block({"key": "demo", "name": "Demo", "family": "Demo", "prs": {"aliases": ["demo"]}}, None)
    assert field_missing == "pending"
    assert block_missing["available"] is False and block_missing["pending"] is True
    assert block_missing["total"] is None
    assert block_missing["note"] == "NPU PR snapshot unavailable"


def test_load_prs_snapshot_valid_missing_invalid_and_window(tmp_path: Path):
    site = tmp_path / "site"
    write_prs_snapshot(
        site,
        merged=[pr_item(1, "[NPU] deepseek-v4: one", merged_at="2026-12-20T10:00:00Z")],
        open_prs=[pr_item(2, "[NPU] glm-5.3: two", state="open", created_at="2026-12-21T10:00:00Z")],
        start="2025-12-26",
        end="2026-12-25",
    )
    snapshot, warnings = load_prs_snapshot(site, {"source": PRS_SOURCE}, at="2026-12-26T02:30:00Z")
    assert warnings == []
    assert snapshot is not None
    assert len(snapshot["merged"]) == 1 and len(snapshot["open"]) == 1
    assert snapshot["window_start"] == "2025-12-26" and snapshot["window_end"] == "2026-12-25"
    # Missing snapshot => warning and None (never an empty-but-available snapshot).
    missing_site = tmp_path / "missing"
    snapshot, warnings = load_prs_snapshot(missing_site, None, at="2026-12-26T02:30:00Z")
    assert snapshot is None
    assert [w["code"] for w in warnings] == [PRS_WARNING_CODE]
    assert warnings[0]["at"] == "2026-12-26T02:30:00Z"
    assert "stays pending" in warnings[0]["message"]
    assert "not zero" in warnings[0]["message"]
    # Invalid JSON / missing arrays / unavailable open snapshot => pending + warning.
    bad_site = tmp_path / "bad"
    write_prs_snapshot(bad_site)
    (bad_site / "api" / "npu-prs" / "merged-trend.json").write_text("{not json", encoding="utf-8")
    snapshot, warnings = load_prs_snapshot(bad_site, None, at="2026-12-26T02:30:00Z")
    assert snapshot is None and len(warnings) == 1 and warnings[0]["code"] == PRS_WARNING_CODE
    unavail_site = tmp_path / "unavail"
    write_prs_snapshot(unavail_site, open_available=False)
    snapshot, warnings = load_prs_snapshot(unavail_site, None, at="2026-12-26T02:30:00Z")
    assert snapshot is None and len(warnings) == 1 and "unavailable" in warnings[0]["message"]
    # Window falls back to the configured 365 days ending at ``at`` when absent.
    fallback_site = tmp_path / "fallback"
    write_prs_snapshot(fallback_site, merged=[], open_prs=[])
    merged_path = fallback_site / "api" / "npu-prs" / "merged-trend.json"
    import json

    doc = json.loads(merged_path.read_text(encoding="utf-8"))
    doc.pop("start", None)
    doc.pop("end", None)
    merged_path.write_text(json.dumps(doc), encoding="utf-8")
    snapshot, warnings = load_prs_snapshot(fallback_site, {"window_days": 365}, at="2026-12-26T02:30:00Z")
    assert warnings == [] and snapshot is not None
    assert snapshot["window_end"] == "2026-12-26"
    assert snapshot["window_start"] == "2025-12-27"
