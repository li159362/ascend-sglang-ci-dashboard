"""Unit tests for PR role metadata (K-07: co-authors/reviewers/merger/updated_at).

No network: the GraphQL transport is driven by an injected ``post`` callable and
the REST fallback by an in-memory ``get_json``; cache tests use ``tmp_path``.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

from collector.npu_prs.roles import (
    ROLES_CACHE_VERSION,
    ROLES_WARNING_CODE,
    GraphQLRolesTransport,
    MethodRolesTransport,
    RestRolesTransport,
    RolesCache,
    collect_pr_roles,
    resolve_roles_transport,
)
from collector.npu_prs.search import SearchClient
from tests.unit.npu_prs.support import FakeGitHub, make_pr


def _pr(number: int, *, updated_at: str = "2026-12-20T00:00:00Z", merged_at: str = "2026-12-19T00:00:00Z") -> dict:
    return {
        "number": number,
        "repo": "sgl-project/sglang",
        "title": f"PR {number}",
        "author": "alice",
        "url": f"https://github.com/sgl-project/sglang/pull/{number}",
        "state": "merged",
        "draft": False,
        "created_at": "2026-12-18T00:00:00Z",
        "merged_at": merged_at,
        "closed_at": merged_at,
        "updated_at": updated_at,
        "labels": ["npu"],
        "criteria": ["label:npu"],
        "sections": [],
        "coauthors": None,
        "reviewers": None,
        "merged_by": None,
    }


def _graphql_repository(numbers: list[int]) -> dict:
    repo = {}
    for index, number in enumerate(numbers):
        repo[f"p{index}"] = {
            "number": number,
            "updatedAt": "2026-12-21T00:00:00Z",
            "mergedAt": "2026-12-20T00:00:00Z",
            "mergedBy": {"login": "maint"},
            "author": {"login": "alice"},
            "reviews": {
                "totalCount": 7,
                "nodes": [
                    {"state": "COMMENTED", "author": {"login": "claude", "__typename": "Bot"}},
                    {"state": "COMMENTED", "author": {"login": "sglang-bot", "__typename": "User"}},
                    {"state": "COMMENTED", "author": {"login": "alice", "__typename": "User"}},
                    {"state": "APPROVED", "author": {"login": "bob", "__typename": "User"}},
                    {"state": "APPROVED", "author": {"login": "bob", "__typename": "User"}},
                ],
            },
            "commits": {
                "totalCount": 5,
                "nodes": [
                    {
                        "commit": {
                            "message": "[NPU] first",
                            "author": {"user": {"login": "alice", "__typename": "User"}, "email": "a@x"},
                            "parents": {"totalCount": 1},
                        }
                    },
                    {
                        "commit": {
                            "message": "Merge branch 'main'",
                            "author": {"user": {"login": "bob", "__typename": "User"}, "email": "b@x"},
                            "parents": {"totalCount": 2},
                        }
                    },
                    {
                        "commit": {
                            "message": "[NPU] bot commit",
                            "author": {
                                "user": {"login": "devin-ai-integration[bot]", "__typename": "Bot"},
                                "email": "devin@x",
                            },
                            "parents": {"totalCount": 1},
                        }
                    },
                    {
                        "commit": {
                            "message": (
                                "Co-Authored-By: Gemini 4 Carbon "
                                "<176961590+gemini-code-assist[bot]@users.noreply.github.com>\n"
                                "Co-Authored-By: Claude Opus 5.5 <noreply@anthropic.com>"
                            ),
                            "author": {
                                "user": {"login": "alice", "__typename": "User"},
                                "email": "a@x",
                            },
                            "parents": {"totalCount": 1},
                        }
                    },
                    {
                        "commit": {
                            "message": "[NPU] unlinked commit",
                            "author": {
                                "user": None,
                                "email": "12345+carol@users.noreply.github.com",
                            },
                            "parents": {"totalCount": 1},
                        }
                    },
                ],
            },
        }
    return repo


def _post(payload: dict) -> dict:
    numbers = [int(value) for value in re.findall(r"pullRequest\(number: (\d+)\)", payload["query"])]
    return {"data": {"repository": _graphql_repository(numbers)}}


def test_graphql_transport_batches_and_parses_roles() -> None:
    transport = GraphQLRolesTransport(post=_post, batch_size=2)
    records, errors = transport.fetch("sgl-project/sglang", [7, 8, 9])
    assert errors == {}
    assert sorted(records) == [7, 8, 9]
    assert transport.batch_count == 2
    assert transport.request_count == 2
    record = records[7]
    assert record["merged_by"] == "maint"
    assert record["updated_at"] == "2026-12-21T00:00:00Z"
    # Commit authors (merge commits and linked bots included), GitHub-noreply
    # trailers included, unlinked non-noreply authors/trailers skipped, PR
    # author excluded.
    assert record["coauthors"] == [
        "bob",
        "carol",
        "devin-ai-integration[bot]",
        "gemini-code-assist[bot]",
    ]
    # Author's own review and the GitHub App Bot (claude) are excluded;
    # sglang-bot (plain User login, as in AMD's data) and bob are kept.
    assert record["reviewers"] == ["bob", "sglang-bot"]
    # reviews.totalCount (7) > nodes (5): marked truncated, honestly.
    assert record["truncated"] is True


def test_graphql_transport_reports_alias_errors_without_losing_other_prs() -> None:
    def post(payload: dict) -> dict:
        numbers = [int(value) for value in re.findall(r"pullRequest\(number: (\d+)\)", payload["query"])]
        repo = _graphql_repository([numbers[0]])
        if len(numbers) > 1:
            repo["p1"] = None
        return {
            "data": {"repository": repo},
            "errors": [{"path": ["repository", "p1"], "message": "Could not resolve to a PullRequest"}],
        }

    transport = GraphQLRolesTransport(post=post, batch_size=2)
    records, errors = transport.fetch("sgl-project/sglang", [7, 8])
    assert sorted(records) == [7]
    assert errors == {8: "Could not resolve to a PullRequest"}


def test_graphql_transport_marks_batch_error_when_repository_missing() -> None:
    transport = GraphQLRolesTransport(
        post=lambda payload: {"data": {"repository": None}, "errors": [{"message": "rate limited"}]},
        batch_size=2,
    )
    records, errors = transport.fetch("sgl-project/sglang", [7, 8])
    assert records == {}
    assert errors == {7: "rate limited", 8: "rate limited"}


def test_rest_transport_parses_details_reviews_and_commits() -> None:
    calls: list[tuple[str, dict]] = []

    def get_json(path: str, params=None):
        calls.append((path, dict(params or {})))
        if path == "/repos/o/r/pulls/7":
            return {
                "user": {"login": "alice"},
                "merged_by": {"login": "maint"},
                "merged_at": "2026-12-20T00:00:00Z",
                "updated_at": "2026-12-21T00:00:00Z",
            }
        if path.endswith("/reviews"):
            return [
                {"user": {"login": "claude[bot]"}, "state": "COMMENTED"},
                {"user": {"login": "sglang-bot"}, "state": "COMMENTED"},
                {"user": {"login": "alice"}, "state": "COMMENTED"},
                {"user": {"login": "bob"}, "state": "APPROVED"},
            ]
        if path.endswith("/commits"):
            return [
                {"author": {"login": "alice"}, "commit": {"message": "init"}},
                {"author": {"login": "bob"}, "commit": {"message": "Merge branch 'main'", "author": {"email": "b@x"}}},
                {
                    "author": None,
                    "commit": {
                        "message": "Co-Authored-By: Gemini <176961590+gemini-code-assist[bot]@users.noreply.github.com>",
                        "author": {"email": "nobody@example.com"},
                    },
                },
            ]
        raise AssertionError(path)

    transport = RestRolesTransport(get_json, min_interval=0.0, sleep=lambda _: None, monotonic=lambda: 0.0)
    records, errors = transport.fetch("o/r", [7])
    assert errors == {}
    record = records[7]
    assert record["merged_by"] == "maint"
    assert record["coauthors"] == ["bob", "gemini-code-assist[bot]"]
    assert record["reviewers"] == ["bob", "sglang-bot"]
    assert record["truncated"] is False
    assert transport.request_count == 3


def test_cache_is_keyed_by_updated_at_and_failed_prs_are_not_cached(tmp_path: Path) -> None:
    prs = [_pr(1), _pr(2)]
    cache_path = tmp_path / "pr-roles.json"
    calls: list[list[int]] = []
    fail_2 = {"value": True}

    def fetch(repo: str, numbers):
        calls.append(list(numbers))
        records = {}
        errors = {}
        for number in numbers:
            if number == 2 and fail_2["value"]:
                errors[number] = "HTTP 502"
                continue
            records[number] = {
                "number": number,
                "updated_at": prs[0]["updated_at"] if number == 1 else prs[1]["updated_at"],
                "merged_at": prs[0]["merged_at"],
                "merged_by": "maint",
                "coauthors": ["bob"],
                "reviewers": [],
                "truncated": False,
            }
        return records, errors

    transport = MethodRolesTransport(fetch, source="graphql")
    cache = RolesCache(cache_path)
    summary1, warnings1 = collect_pr_roles(
        prs, repo="sgl-project/sglang", transport=transport, cache=cache, at="2026-12-21T00:00:00Z"
    )
    assert calls == [[1, 2]]
    assert summary1["fetched"] == 1 and summary1["failed"] == 1
    assert summary1["cache_written"] is True
    assert [warning["code"] for warning in warnings1] == [ROLES_WARNING_CODE]
    assert prs[0]["coauthors"] == ["bob"] and prs[0]["merged_by"] == "maint"
    assert prs[1]["coauthors"] is None and prs[1]["reviewers"] is None and prs[1]["merged_by"] is None
    raw = json.loads(cache_path.read_text(encoding="utf-8"))
    assert raw["version"] == ROLES_CACHE_VERSION
    assert sorted(raw["items"]) == ["1"]

    # Warm run: PR 1 hits the cache; failed PR 2 is retried (different updated_at
    # is not needed because it was never cached).
    fail_2["value"] = False
    prs2 = [_pr(1), _pr(2)]
    summary2, warnings2 = collect_pr_roles(
        prs2, repo="sgl-project/sglang", transport=transport, cache=cache, at="2026-12-21T00:00:00Z"
    )
    assert calls[-1] == [2]
    assert summary2["cache_hits"] == 1 and summary2["fetched"] == 1 and summary2["failed"] == 0
    assert warnings2 == []
    assert prs2[1]["coauthors"] == ["bob"]

    # Changed updated_at on a cached PR forces a refetch; unchanged stays cached.
    prs3 = [_pr(1, updated_at="2026-12-22T00:00:00Z"), _pr(2)]
    summary3, _ = collect_pr_roles(
        prs3, repo="sgl-project/sglang", transport=transport, cache=cache, at="2026-12-23T00:00:00Z"
    )
    assert calls[-1] == [1]
    assert summary3["cache_hits"] == 1 and summary3["fetched"] == 1

    # use_cache=False ignores and never writes the cache.
    prs4 = [_pr(1), _pr(2)]
    before = cache_path.read_bytes()
    summary4, _ = collect_pr_roles(
        prs4, repo="sgl-project/sglang", transport=transport, cache=None, at="2026-12-24T00:00:00Z", use_cache=False
    )
    assert len(summary4["errors"]) == 0 and summary4["cache_hits"] == 0 and summary4["cache_written"] is False
    assert cache_path.read_bytes() == before


def test_truncated_flag_counts_once_for_fetched_and_cached(tmp_path: Path) -> None:
    prs = [_pr(1), _pr(2)]

    def fetch(repo: str, numbers):
        return (
            {
                number: {
                    "number": number,
                    "updated_at": prs[0]["updated_at"],
                    "merged_at": prs[0]["merged_at"],
                    "merged_by": "maint",
                    "coauthors": [],
                    "reviewers": [],
                    "truncated": True,
                }
                for number in numbers
            },
            {},
        )

    cache = RolesCache(tmp_path / "pr-roles.json")
    transport = MethodRolesTransport(fetch, source="graphql")
    first, _ = collect_pr_roles(
        prs, repo="sgl-project/sglang", transport=transport, cache=cache, at="2026-12-21T00:00:00Z"
    )
    assert first["fetched"] == 2 and first["truncated"] == 2
    second, _ = collect_pr_roles(
        prs, repo="sgl-project/sglang", transport=transport, cache=cache, at="2026-12-22T00:00:00Z"
    )
    assert second["cache_hits"] == 2 and second["truncated"] == 2


def test_missing_transport_keeps_roles_null_with_one_warning(tmp_path: Path) -> None:
    prs = [_pr(1), _pr(2)]
    summary, warnings = collect_pr_roles(
        prs,
        repo="sgl-project/sglang",
        transport=None,
        cache=RolesCache(tmp_path / "pr-roles.json"),
        at="2026-12-21T00:00:00Z",
    )
    assert summary["available"] is False
    assert summary["failed"] == 2 and summary["fetched"] == 0
    assert all(pr["coauthors"] is None and pr["reviewers"] is None and pr["merged_by"] is None for pr in prs)
    assert [warning["code"] for warning in warnings] == [ROLES_WARNING_CODE]
    assert "transport unavailable" in summary["errors"][0]["error"]


def test_resolve_roles_transport_uses_injected_fake_through_search_client() -> None:
    fake = FakeGitHub(
        merged=[
            make_pr(
                1,
                merged_at="2026-12-20T00:00:00Z",
                reviewers=("bob",),
                coauthors=("carol",),
                merged_by="maint",
            )
        ]
    )
    search = SearchClient(fake, min_interval=0.0, sleep=lambda _: None, monotonic=lambda: 0.0)
    transport = resolve_roles_transport(search, get_json=search.get_json)
    records, errors = transport.fetch("sgl-project/sglang", [1])
    assert errors == {}
    assert records[1]["coauthors"] == ["carol"]
    assert records[1]["reviewers"] == ["bob"]
    assert records[1]["merged_by"] == "maint"
    assert fake.roles_calls == [{"repo": "sgl-project/sglang", "numbers": [1]}]


def test_method_transport_rejects_bad_results() -> None:
    transport = MethodRolesTransport(lambda repo, numbers: "not-a-tuple")
    try:
        transport.fetch("o/r", [1])
    except Exception as exc:  # RolesError
        assert "must return (records, errors)" in str(exc)
    else:  # pragma: no cover
        raise AssertionError("expected a RolesError")
