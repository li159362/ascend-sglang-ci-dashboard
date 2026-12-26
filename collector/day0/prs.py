"""Day-0 NPU PR attribution (confirmed 2026-12-26).

Identity is ``label:npu`` only: this module consumes the already-filtered
``npu_prs`` (merged) and ``open_prs`` (open) arrays from the NPU PRs page
snapshots. It never re-implements inclusion from titles/authors/labels, never
uses the noisy ``deepseek`` label, never uses PR sections and has no
all-PR/non-NPU denominator.

Attribution is by PR title aliases configured per model under ``models[].prs``:

* case-insensitive, token-based; ``-`` / ``_`` / space / dot are equivalent
  separators (tokens are alphanumeric runs, with ``/`` kept as a list token so
  ``qwen3.5/3.6`` is one alias and ``qwen3.5`` still matches before ``/``);
* word/token boundaries; a version alias is not allowed to match a numeric
  continuation (``deepseek-v4`` does not match ``deepseek-v4.1``);
* ``aliases`` / ``variant_aliases`` / ``context_aliases`` are explicit;
* ``base_aliases`` + ``variant_tokens`` + ``sibling_tokens`` implement the
  base-only rule (base-only titles count for every variant of the base; a
  sibling token suppresses base-only attribution; variant-specific tokens win);
* ``exclude_after`` lets a base alias skip occurrences that are part of a
  variant name (e.g. GLM-5.3 does not match ``glm5.3-flash``);
* multi-model titles match every model independently;
* ``Revert`` titles get ``revert=True`` but do not change counts;
* the day0 title flag is intentionally not evaluated.

A missing/invalid snapshot yields a pending block with ``null`` counts (never
0) and a warning; a model without PR alias configuration is also pending, not
0.
"""

from __future__ import annotations

import json
import re
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

PRS_SOURCE = "npu-prs"
PRS_WARNING_CODE = "PRS_SOURCE_MISSING"
DEFAULT_MERGED_SNAPSHOT = "api/npu-prs/merged-trend.json"
DEFAULT_OPEN_SNAPSHOT = "api/npu-prs/open.json"

_TOKEN_RE = re.compile(r"[a-z0-9]+|/")
_PURE_INT_RE = re.compile(r"^\d{1,2}$")
_PR_PENDING_NOTE = "NPU PR snapshot unavailable"
_PR_UNCONFIGURED_NOTE = "PR title aliases are not configured for this model"


def normalize_title(text: str) -> list[str]:
    """Lowercase and tokenize a title/alias.

    ``-``/``_``/space/dot are separators; ``/`` is retained as its own token so
    slash lists such as ``qwen3.5/3.6`` stay distinguishable from a numeric
    version continuation (``deepseek-v4.1`` -> ``deepseek v4 1``).
    """
    if not isinstance(text, str):
        return []
    return _TOKEN_RE.findall(text.lower())


def _alias_tokens(aliases: Iterable[Any]) -> list[tuple[str, tuple[str, ...]]]:
    out: list[tuple[str, tuple[str, ...]]] = []
    for alias in aliases or []:
        if not isinstance(alias, str) or not alias.strip():
            continue
        tokens = tuple(normalize_title(alias))
        if tokens:
            out.append((alias.strip(), tokens))
    return out


def _context_specs(raw: Any) -> list[tuple[str, tuple[str, ...], tuple[tuple[str, ...], ...]]]:
    out: list[tuple[str, tuple[str, ...], tuple[tuple[str, ...], ...]]] = []
    if not isinstance(raw, list):
        return out
    for item in raw:
        if not isinstance(item, Mapping):
            continue
        alias = item.get("alias")
        if not isinstance(alias, str) or not alias.strip():
            continue
        alias_tokens = tuple(normalize_title(alias))
        if not alias_tokens:
            continue
        requires_raw = item.get("requires")
        requires: list[tuple[str, ...]] = []
        if isinstance(requires_raw, list):
            for req in requires_raw:
                if isinstance(req, str) and req.strip():
                    tokens = tuple(normalize_title(req))
                    if tokens:
                        requires.append(tokens)
        out.append((alias.strip(), alias_tokens, tuple(requires)))
    return out


def _contains(tokens: Sequence[str], phrase: Sequence[str]) -> bool:
    if not phrase:
        return False
    width = len(phrase)
    for index in range(0, len(tokens) - width + 1):
        if tuple(tokens[index : index + width]) == tuple(phrase):
            return True
    return False


def _find_alias(
    tokens: Sequence[str],
    alias_tokens: Sequence[str],
    *,
    exclude_after: Sequence[tuple[str, ...]] = (),
    require_tokens: Sequence[Sequence[str]] = (),
    numeric_boundary: bool = True,
) -> list[int]:
    """Return start indices where ``alias_tokens`` matches with valid boundaries."""
    width = len(alias_tokens)
    if not width or width > len(tokens):
        return []
    if require_tokens and not all(_contains(tokens, req) for req in require_tokens):
        return []
    hits: list[int] = []
    for index in range(0, len(tokens) - width + 1):
        if tuple(tokens[index : index + width]) != tuple(alias_tokens):
            continue
        end = index + width
        next_token = tokens[end] if end < len(tokens) else None
        # A version alias must not match a numeric continuation:
        # deepseek-v4 must not match deepseek-v4.1 (tokens ... v4 1).
        # Variant tokens/aliases (e.g. DSV4-Flash 0731) opt out of this rule.
        if numeric_boundary and next_token is not None and _PURE_INT_RE.match(next_token):
            continue
        if exclude_after and next_token is not None:
            if any(
                _contains(tokens[end:], phrase) and tuple(tokens[end : end + len(phrase)]) == phrase
                for phrase in exclude_after
            ):
                continue
        hits.append(index)
    return hits


def _find_phrase_matches(
    tokens: Sequence[str],
    phrases: Iterable[tuple[str, tuple[str, ...]]],
    *,
    numeric_boundary: bool = True,
) -> list[tuple[str, tuple[str, ...], int]]:
    """Return ``(alias, alias_tokens, start_index)`` for every matched phrase."""
    hits: list[tuple[str, tuple[str, ...], int]] = []
    for alias, phrase in phrases:
        for index in _find_alias(tokens, phrase, numeric_boundary=numeric_boundary):
            hits.append((alias, phrase, index))
    return hits


def _phrase_present(tokens: Sequence[str], phrases: Sequence[tuple[str, tuple[str, ...]]]) -> list[str]:
    matched: list[str] = []
    for alias, phrase in phrases:
        if _contains(tokens, phrase):
            matched.append(alias)
    return matched


def _prs_config(model: Mapping[str, Any]) -> Mapping[str, Any] | None:
    raw = model.get("prs")
    return raw if isinstance(raw, Mapping) else None


def has_alias_config(cfg: Mapping[str, Any] | None) -> bool:
    """True when an alias config mapping has at least one matching rule."""
    if not isinstance(cfg, Mapping):
        return False
    for field_name in (
        "aliases",
        "variant_aliases",
        "base_aliases",
        "variant_tokens",
        "sibling_tokens",
        "context_aliases",
    ):
        value = cfg.get(field_name)
        if value:
            return True
    return False


def has_pr_aliases(model: Mapping[str, Any]) -> bool:
    return has_alias_config(_prs_config(model))


def match_alias_config(text: str, cfg: Mapping[str, Any] | None) -> dict[str, str] | None:
    """Match a title/path against a normalized alias config mapping.

    Returns ``{"match": "base"|"variant", "matched_alias": ...}`` or ``None``.
    Used for NPU PR titles (``models[].prs``) and registered NPU test paths
    (``models[].tests``) with the same base-only / sibling / variant rules.
    """
    if not isinstance(text, str) or not text.strip() or not isinstance(cfg, Mapping):
        return None
    tokens = normalize_title(text)
    if not tokens:
        return None

    exclude_after = tuple(
        phrase for _alias, phrase in _alias_tokens(cfg.get("exclude_after") or [])
    )

    # Explicit aliases and context aliases are base matches; variant_aliases are
    # explicit variant matches.
    base_candidates: list[tuple[int, str]] = []
    for alias, phrase, _index in _find_phrase_matches(
        tokens, _alias_tokens(cfg.get("aliases") or [])  # type: ignore[arg-type]
    ):
        # Explicit aliases may carry exclude_after (e.g. GLM-5.3 base).
        if exclude_after and _alias_blocked_by_exclude(tokens, phrase, exclude_after):
            continue
        base_candidates.append((len(phrase), alias))
    for alias, phrase, requires in _context_specs(cfg.get("context_aliases")):
        if _find_alias(tokens, phrase, exclude_after=exclude_after, require_tokens=requires):
            base_candidates.append((len(phrase), alias))

    variant_candidates: list[tuple[int, str]] = []
    for alias, phrase, _index in _find_phrase_matches(
        tokens,
        _alias_tokens(cfg.get("variant_aliases") or []),  # type: ignore[arg-type]
        numeric_boundary=False,
    ):
        variant_candidates.append((len(phrase), alias))

    # Base-family rule: base alias + optional variant/sibling tokens.
    base_aliases = _alias_tokens(cfg.get("base_aliases") or [])
    variant_tokens = _alias_tokens(cfg.get("variant_tokens") or [])
    sibling_tokens = _alias_tokens(cfg.get("sibling_tokens") or [])
    base_hits = _find_phrase_matches(tokens, base_aliases)
    variant_hits = _find_phrase_matches(tokens, variant_tokens, numeric_boundary=False)
    sibling_hits = _phrase_present(tokens, sibling_tokens)
    if base_hits:
        chosen_base = max(base_hits, key=lambda item: (len(item[1]), -item[2]))
        base_alias = chosen_base[0]
        if variant_hits:
            chosen_variant = max(variant_hits, key=lambda item: (len(item[1]), -item[2]))
            variant_token = chosen_variant[0]
            # Keep the stronger variant candidate as the visible match.
            variant_candidates.append(
                (len(chosen_base[1]) + len(chosen_variant[1]), f"{base_alias} + {variant_token}")
            )
        elif not sibling_hits:
            base_candidates.append((len(chosen_base[1]), base_alias))

    if variant_candidates:
        _size, alias = max(variant_candidates, key=lambda item: (item[0], -len(item[1])))
        return {"match": "variant", "matched_alias": alias}
    if base_candidates:
        _size, alias = max(base_candidates, key=lambda item: (item[0], -len(item[1])))
        return {"match": "base", "matched_alias": alias}
    return None


def match_pr_title(title: str, model: Mapping[str, Any] | None = None) -> dict[str, str] | None:
    """Match a PR title against one model's alias config.

    Accepts either the model mapping (with a ``prs`` key) or the alias config
    mapping itself.
    """
    if not isinstance(model, Mapping):
        return None
    if "prs" in model:
        cfg = _prs_config(model)
    elif has_alias_config(model):
        cfg = model
    else:
        cfg = None
    return match_alias_config(title, cfg)


def _alias_blocked_by_exclude(
    tokens: Sequence[str], phrase: Sequence[str], exclude_after: Sequence[Sequence[str]]
) -> bool:
    """True when every occurrence of ``phrase`` is followed by an excluded token."""
    width = len(phrase)
    for index in range(0, len(tokens) - width + 1):
        if tuple(tokens[index : index + width]) != tuple(phrase):
            continue
        end = index + width
        next_token = tokens[end] if end < len(tokens) else None
        if next_token is None:
            return False
        if _PURE_INT_RE.match(next_token):
            continue
        if not any(_contains(tokens[end:], excluded) and tuple(tokens[end : end + len(excluded)]) == excluded for excluded in exclude_after):
            return False
    return True


def _is_revert(title: str) -> bool:
    return title.strip().lower().startswith("revert")


def _pr_key(pr: Mapping[str, Any], state: str) -> tuple[str, int | str]:
    repo = pr.get("repo") if isinstance(pr.get("repo"), str) else "sgl-project/sglang"
    number = pr.get("number")
    if not isinstance(number, int):
        number = str(number)
    return repo, number


def _public_pr(pr: Mapping[str, Any], state: str, match: Mapping[str, str], *, revert_badge: bool = True) -> dict[str, Any]:
    title = pr.get("title") if isinstance(pr.get("title"), str) else ""
    number = pr.get("number") if isinstance(pr.get("number"), int) else None
    url = pr.get("url")
    if not isinstance(url, str) or not url:
        repo = pr.get("repo") if isinstance(pr.get("repo"), str) else "sgl-project/sglang"
        url = f"https://github.com/{repo}/pull/{number}" if number is not None else None
    return {
        "number": number,
        "title": title,
        "url": url,
        "state": state,
        "author": pr.get("author") if isinstance(pr.get("author"), str) else None,
        "merged_at": pr.get("merged_at") if isinstance(pr.get("merged_at"), str) else None,
        "created_at": pr.get("created_at") if isinstance(pr.get("created_at"), str) else None,
        "revert": _is_revert(title) if revert_badge else False,
        "match": match.get("match"),
        "matched_alias": match.get("matched_alias"),
    }


def _pending_block(snapshot: Mapping[str, Any] | None, *, note: str, source: str = PRS_SOURCE) -> dict[str, Any]:
    return {
        "total": None,
        "merged": None,
        "open": None,
        "items": [],
        "available": snapshot is not None,
        "pending": True,
        "note": note,
        "source": source,
        "window_start": snapshot.get("window_start") if snapshot else None,
        "window_end": snapshot.get("window_end") if snapshot else None,
    }


def build_prs_block(
    model: Mapping[str, Any],
    snapshot: Mapping[str, Any] | None,
    *,
    source: str = PRS_SOURCE,
    revert_badge: bool = True,
) -> tuple[dict[str, Any], str]:
    """Build one model's ``prs`` block and field status.

    ``snapshot`` is ``None`` when the NPU PR source is unavailable; counts stay
    ``None``/pending (never 0). Models without PR alias config are pending too.
    """
    if snapshot is None:
        return _pending_block(None, note=_PR_PENDING_NOTE, source=source), "pending"
    if not has_pr_aliases(model):
        return _pending_block(snapshot, note=_PR_UNCONFIGURED_NOTE, source=source), "pending"

    items: list[dict[str, Any]] = []
    seen: set[tuple[str, int | str]] = set()
    for state, key in (("merged", "merged"), ("open", "open")):
        for raw in snapshot.get(key) or []:
            if not isinstance(raw, Mapping):
                continue
            pr_key = _pr_key(raw, state)
            if pr_key in seen:
                continue
            seen.add(pr_key)
            matched = match_pr_title(raw.get("title") or "", model)
            if matched is None:
                continue
            items.append(_public_pr(raw, state, matched, revert_badge=revert_badge))

    def sort_key(item: Mapping[str, Any]) -> tuple[str, int]:
        stamp = item.get("merged_at") or item.get("created_at") or ""
        number = item.get("number") if isinstance(item.get("number"), int) else 0
        return (str(stamp), number)

    items.sort(key=sort_key, reverse=True)
    merged = sum(1 for item in items if item["state"] == "merged")
    open_count = sum(1 for item in items if item["state"] == "open")
    block = {
        "total": merged + open_count,
        "merged": merged,
        "open": open_count,
        "items": items,
        "available": True,
        "pending": False,
        "note": None,
        "source": source,
        "window_start": snapshot.get("window_start"),
        "window_end": snapshot.get("window_end"),
        "snapshot_generated_at": snapshot.get("generated_at"),
        "identity": "label:npu",
        "attribution": "title_aliases",
    }
    return block, "confirmed"


def _warning(at: str, message: str, source: str) -> dict[str, str]:
    return {"code": PRS_WARNING_CODE, "message": message, "source": source, "at": at}


def load_prs_snapshot(
    site_dir: str | Path,
    policy: Mapping[str, Any] | None,
    *,
    at: str,
) -> tuple[dict[str, Any] | None, list[dict[str, str]]]:
    """Load the NPU PR page snapshots used for Day-0 PR attribution.

    Consumes ``npu_prs`` (merged) from ``merged-trend.json`` and ``open_prs``
    from ``open.json``; both are required. A missing/invalid snapshot returns
    ``(None, warnings)`` so the service can publish pending blocks + a warning
    instead of fake zeros.
    """
    policy = policy or {}
    site = Path(site_dir)
    merged_rel = policy.get("merged_snapshot") or DEFAULT_MERGED_SNAPSHOT
    open_rel = policy.get("open_snapshot") or DEFAULT_OPEN_SNAPSHOT
    merged_path = site / str(merged_rel)
    open_path = site / str(open_rel)
    errors: list[str] = []
    docs: dict[str, dict[str, Any]] = {}

    for name, path, array_key in (
        ("merged", merged_path, "npu_prs"),
        ("open", open_path, "open_prs"),
    ):
        if not path.is_file():
            errors.append(f"{name} snapshot not found at {path}")
            continue
        try:
            doc = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError) as exc:
            errors.append(f"{name} snapshot could not be read at {path}: {exc}")
            continue
        if not isinstance(doc, dict) or not isinstance(doc.get(array_key), list):
            errors.append(f"{name} snapshot at {path} has no {array_key} list")
            continue
        if name == "open" and doc.get("available") is False:
            errors.append(f"open snapshot at {path} is marked unavailable")
            continue
        docs[name] = doc

    if errors:
        message = (
            "NPU PR snapshot could not be loaded ("
            + "; ".join(errors)
            + "); Day-0 PR attribution stays pending (not zero)."
        )
        return None, [_warning(at, message, str(merged_path))]

    merged_doc = docs["merged"]
    open_doc = docs["open"]
    window_start = merged_doc.get("start")
    window_end = merged_doc.get("end")
    window_days = policy.get("window_days", 365)
    if not isinstance(window_days, int) or isinstance(window_days, bool) or window_days <= 0:
        window_days = 365
    if not isinstance(window_start, str) or not isinstance(window_end, str):
        try:
            end_date = date.fromisoformat(at[:10])
            window_end = end_date.isoformat()
            window_start = (end_date - timedelta(days=window_days - 1)).isoformat()
        except ValueError:
            window_start = None
            window_end = None
    generated = merged_doc.get("generated_at") or open_doc.get("generated_at")
    snapshot = {
        "merged": list(merged_doc["npu_prs"]),
        "open": list(open_doc["open_prs"]),
        "window_start": window_start,
        "window_end": window_end,
        "generated_at": generated if isinstance(generated, str) else None,
        "source": policy.get("source", PRS_SOURCE),
        "merged_generated_at": merged_doc.get("generated_at"),
        "open_generated_at": open_doc.get("generated_at"),
    }
    return snapshot, []


__all__ = [
    "DEFAULT_MERGED_SNAPSHOT",
    "DEFAULT_OPEN_SNAPSHOT",
    "PRS_SOURCE",
    "PRS_WARNING_CODE",
    "build_prs_block",
    "has_alias_config",
    "has_pr_aliases",
    "load_prs_snapshot",
    "match_alias_config",
    "match_pr_title",
    "normalize_title",
]
