import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from arai import classifier
from arai.classify import (
    PROMPT_VERSION,
    _as_result_object,
    _batch_results,
    _select_stratified,
    _validate_result,
    pilot_metrics,
)
from arai.collect import split_weeks
from arai.normalize import (
    _language,
    _problem_no,
    is_empty,
    is_reference_only,
    is_trivial,
    should_exclude_empty_review_body,
)


def test_split_weeks():
    assert list(split_weeks(date(2024, 1, 1), date(2024, 1, 15))) == [
        (date(2024, 1, 1), date(2024, 1, 7)),
        (date(2024, 1, 8), date(2024, 1, 14)),
        (date(2024, 1, 15), date(2024, 1, 15)),
    ]


def test_fixed_pr10_fixture_has_required_teacher_comments():
    data = json.loads(Path("tests/fixtures/pr10.json").read_text(encoding="utf-8"))
    actual = {(row["comment"]["user"]["login"], row["comment"]["id"]) for row in data["comments"]}
    assert {("oda", 1970942846), ("oda", 1983240238), ("nodchip", 1973071593)} <= actual


@pytest.mark.network
def test_github_pr10_contains_required_teacher_comments():
    from arai.github_client import GitHubClient

    client = GitHubClient()
    comments = []
    for endpoint in ("pulls/10/comments", "issues/10/comments", "pulls/10/reviews"):
        comments.extend(client.get("/repos/mura0086/arai60/" + endpoint, {"per_page": 100}).json())
    actual = {(row.get("user", {}).get("login"), row["id"]) for row in comments}
    assert {("oda", 1970942846), ("oda", 1983240238), ("nodchip", 1973071593)} <= actual


def test_normalization_problem_number_and_columns(tmp_path, monkeypatch):
    from arai import normalize as module

    fixture = Path.cwd() / "tests/fixtures/pr10.json"
    raw = tmp_path / "raw" / "pr"
    raw.mkdir(parents=True)
    fixture_text = fixture.read_text(encoding="utf-8")
    monkeypatch.chdir(tmp_path)
    (tmp_path / "data/raw/pr").mkdir(parents=True)
    (tmp_path / "data/raw/pr/fixture.json").write_text(fixture_text, encoding="utf-8")
    normalized_count = module.normalize()
    result = pd.read_parquet("data/interim/comments.parquet")
    assert normalized_count >= 3
    assert {"1970942846", "1983240238", "1973071593"} <= set(result.comment_id)
    assert "md" in set(result.language)
    assert _language("solution.py") == "py"


def test_problem_number_extraction():
    assert _problem_no("2. Add Two Numbers", None) == "2"
    assert _problem_no("solution", "123_solution.py") == "123"


def test_openai_compatible_client_uses_gemini_config(monkeypatch):
    options = {}

    def fake_openai(**kwargs):
        options.update(kwargs)
        response = SimpleNamespace(
            choices=[SimpleNamespace(message=SimpleNamespace(content='{"ok":true}'))]
        )
        return SimpleNamespace(
            chat=SimpleNamespace(
                completions=SimpleNamespace(create=lambda **request: response)
            )
        )

    monkeypatch.setenv("GEMINI_API_KEY", "fixture-key")
    monkeypatch.setattr(classifier, "OpenAI", fake_openai)
    monkeypatch.setattr(classifier.time, "monotonic", lambda: 2.0)
    sleeps = []
    monkeypatch.setattr(classifier.time, "sleep", sleeps.append)
    client = classifier.OpenAICompatibleClassifier(
        {
            "model": "gemini-3.5-flash-lite",
            "base_url": "https://generativelanguage.googleapis.com/v1beta/openai/",
            "api_key_env": "GEMINI_API_KEY",
            "requests_per_minute": 10,
        }
    )
    client.last_request = 1.0
    assert client.complete_json("{}") == {"ok": True}
    assert options["base_url"].startswith("https://generativelanguage.googleapis.com/")
    assert bool(options["api_key"])
    assert sleeps == [5.0]


def test_classifier_accepts_singleton_object_array():
    assert _as_result_object([{"primary": "other"}]) == {"primary": "other"}
    with pytest.raises(TypeError):
        _as_result_object([{"primary": "other"}, {"primary": "bug"}])


def test_empty_trivial_and_reference_rules():
    assert is_empty("  \n")
    assert not is_empty("LGTM")
    assert is_trivial("LGTM!")
    assert is_trivial("LGTMです")
    assert is_trivial("よいと思います。")
    assert is_trivial("問題ありません")
    assert is_trivial("ありがとうございます")
    assert not is_trivial("ありがとうございます。ここを修正してください")
    assert is_reference_only("https://example.com/path")
    assert is_reference_only("<https://example.com>")
    assert not is_reference_only("資料はこちら https://example.com")


def test_empty_review_summary_with_inline_comments_is_excluded():
    assert should_exclude_empty_review_body("", "review-1", {"review-1"})
    assert not should_exclude_empty_review_body("", "review-2", {"review-1"})
    assert not should_exclude_empty_review_body("review text", "review-1", {"review-1"})


def test_normalization_joins_review_state_from_excluded_empty_summary(tmp_path, monkeypatch):
    from arai import normalize as module

    raw_dir = tmp_path / "data/raw/pr"
    raw_dir.mkdir(parents=True)
    payload = {
        "pr": {
            "repository_url": "https://api.github.com/repos/example/leetcode",
            "number": 1,
            "title": "1. Example",
            "user": {"login": "learner"},
        },
        "comments": [
            {"kind": "review_body", "comment": {"id": 100, "state": "APPROVED", "user": {"login": "oda"}, "body": ""}},
            {"kind": "review_comment", "comment": {"id": 200, "pull_request_review_id": 100, "user": {"login": "oda"}, "body": "確認しました", "path": "main.py"}},
            {"kind": "issue_comment", "comment": {"id": 300, "user": {"login": "nodchip"}, "body": "LGTM"}},
        ],
    }
    (raw_dir / "fixture.json").write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.chdir(tmp_path)

    module.normalize()
    result = pd.read_parquet("data/interim/comments.parquet").set_index("comment_id")

    assert "100" not in result.index
    assert result.loc["200", "review_id"] == "100"
    assert result.loc["200", "review_state"] == "APPROVED"
    assert pd.isna(result.loc["300", "review_id"])
    assert pd.isna(result.loc["300", "review_state"])


def test_classifier_fixed_schema_and_body_evidence():
    result = {"is_substantive": True, "labels": [{"id": "l2_01", "confidence": .8}], "primary": "l2_01", "evidence": "要確認"}
    assert _validate_result(result, {"l2_01", "other"}, "ここは要確認です") == result
    with pytest.raises(ValueError, match="primary"):
        _validate_result({**result, "primary": "other"}, {"l2_01", "other"}, "ここは要確認です")
    with pytest.raises(ValueError, match="substring"):
        _validate_result({**result, "evidence": "存在しない"}, {"l2_01", "other"}, "ここは要確認です")
    with pytest.raises(ValueError, match="is_substantive"):
        _validate_result({**result, "new_label_suggestion": None}, {"l2_01", "other"}, "ここは要確認です")


def test_batch_results_requires_exact_comment_ids():
    payload = {"results": [{"comment_id": "1", "primary": "other"}, {"comment_id": "2", "primary": "bug"}]}
    assert set(_batch_results(payload, ["1", "2"])) == {"1", "2"}
    with pytest.raises(ValueError, match="IDs"):
        _batch_results({"results": payload["results"][:1]}, ["1", "2"])


def test_stratified_sample_includes_existing_pilot_records():
    frame = pd.DataFrame([
        {"comment_id": str(i), "author": "oda" if i < 4 else "nodchip", "created_at": f"2024-{(i % 4) + 1:02d}-01", "language": "py" if i % 2 else "cpp"}
        for i in range(8)
    ])
    result = _select_stratified(frame, 4, {"0"})
    assert len(result) == 4
    assert "0" in set(result.comment_id)


def _write_pilot_fixture(tmp_path, *, omit_record=None, stale_record=None, invalid_record=None):
    import hashlib

    import yaml

    labels = [
        {"id": f"l2_{index}", "parent": "l1_0"}
        for index in range(3)
    ]
    taxonomy_path = tmp_path / "data/taxonomy/taxonomy.yaml"
    taxonomy_path.parent.mkdir(parents=True)
    taxonomy_path.write_text(yaml.safe_dump({"labels": labels}), encoding="utf-8")
    taxonomy_hash = hashlib.sha256(taxonomy_path.read_bytes()).hexdigest()
    ids = [str(index) for index in range(30)]
    pilot_path = tmp_path / "data/labeled/pilot_ids.json"
    pilot_path.parent.mkdir(parents=True)
    pilot_path.write_text(json.dumps(ids), encoding="utf-8")
    (tmp_path / "data/interim").mkdir(parents=True)
    pd.DataFrame({"comment_id": ids, "body": ["本文の引用です"] * len(ids)}).to_parquet(
        tmp_path / "data/interim/comments.parquet", index=False
    )
    (tmp_path / "config.yaml").write_text(
        "classifier:\n  provider: gemini\n  model: test-model\n", encoding="utf-8"
    )
    records = []
    for index, comment_id in enumerate(ids):
        if comment_id == omit_record:
            continue
        result = {
            "is_substantive": True,
            "labels": [{"id": f"l2_{index % 3}", "confidence": 0.9}],
            "primary": f"l2_{index % 3}",
            "evidence": "引用",
        }
        if comment_id == invalid_record:
            result["unexpected"] = True
        records.append(
            {
                "comment_id": comment_id,
                "taxonomy_hash": taxonomy_hash,
                "prompt_version": "stale" if comment_id == stale_record else PROMPT_VERSION,
                "provider": "gemini",
                "model": "test-model",
                "status": "classified",
                "result": result,
            }
        )
    (tmp_path / "data/labeled/labels.jsonl").write_text(
        "".join(json.dumps(record) + "\n" for record in records), encoding="utf-8"
    )


def test_pilot_fails_if_any_result_is_missing_or_from_old_prompt(tmp_path, monkeypatch):
    _write_pilot_fixture(tmp_path, omit_record="0", stale_record="1")
    monkeypatch.chdir(tmp_path)

    metrics = pilot_metrics()

    assert metrics["classified_count"] == 28
    assert metrics["pilot_count"] == 30
    assert metrics["incomplete_results"] == 2
    assert not metrics["passed"]


def test_pilot_fails_if_any_result_violates_fixed_schema(tmp_path, monkeypatch):
    _write_pilot_fixture(tmp_path, invalid_record="0")
    monkeypatch.chdir(tmp_path)

    metrics = pilot_metrics()

    assert metrics["schema_violations"] == 1
    assert metrics["incomplete_results"] == 1
    assert not metrics["passed"]


def test_pilot_passes_only_when_all_results_meet_current_thresholds(tmp_path, monkeypatch):
    _write_pilot_fixture(tmp_path)
    monkeypatch.chdir(tmp_path)

    metrics = pilot_metrics()

    assert metrics["classified_count"] == metrics["pilot_count"] == 30
    assert metrics["schema_violations"] == 0
    assert metrics["evidence_substring_rate"] == 1
    assert metrics["passed"]


def test_taxonomy_points_file_drops_records_outside_current_sample(tmp_path):
    from arai.taxonomy import _retain_sample_points

    path = tmp_path / "points.jsonl"
    path.write_text(
        '\n'.join([
            json.dumps({"comment_id": "keep-1", "point": "保持"}),
            json.dumps({"comment_id": "stale", "point": "削除"}),
            json.dumps({"comment_id": "keep-1", "point": "最新"}),
        ]) + "\n",
        encoding="utf-8",
    )

    points = _retain_sample_points(path, ["keep-1", "keep-2"])

    assert points == {"keep-1": "最新"}
    assert [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines()] == [
        {"comment_id": "keep-1", "point": "最新"}
    ]


def test_gemini_daily_quota_is_detected_as_over_60_minute_wait():
    response = SimpleNamespace(
        headers={},
        text='[{"error":{"message":"Generate content requests per day limit exceeded",'
        '"details":[{"quotaMetric":"generativelanguage.googleapis.com/generate_content_free_tier_requests"}]}}]',
    )
    assert classifier.OpenAICompatibleClassifier._retry_after(
        SimpleNamespace(response=response)
    ) == 86400.0
