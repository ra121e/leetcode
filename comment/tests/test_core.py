import json
from datetime import date
from pathlib import Path
from types import SimpleNamespace

import pandas as pd
import pytest

from arai import classifier
from arai.classify import _as_result_object
from arai.collect import split_weeks
from arai.normalize import _language, _problem_no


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


def test_gemini_daily_quota_is_detected_as_over_60_minute_wait():
    response = SimpleNamespace(
        headers={},
        text='[{"error":{"message":"Generate content requests per day limit exceeded",'
        '"details":[{"quotaMetric":"generativelanguage.googleapis.com/generate_content_free_tier_requests"}]}}]',
    )
    assert classifier.OpenAICompatibleClassifier._retry_after(
        SimpleNamespace(response=response)
    ) == 86400.0
