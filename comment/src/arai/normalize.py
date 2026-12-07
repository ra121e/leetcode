"""取得データを講師コメント単位に正規化する。"""

import json
import re
from pathlib import Path

import pandas as pd

TEACHERS = {"nodchip", "oda"}
_URL_RE = re.compile(r"https?://\S+", re.IGNORECASE)
_APPROVAL_RE = re.compile(
    r"(?:lgtm(?:です)?|(?:よい|良い|いい)と思います|問題ないと思います|問題ありません|"
    r"ありがとうございます|ありがとう|確認しました|確認ありがとうございます|賛成です|"
    r"ok(?:です)?|了解です|承知しました|👍|🙆|\+1)[!！。．.、,\s👍🙆]*",
    re.IGNORECASE,
)


def is_empty(body: str | None) -> bool:
    """本文が未入力か空白のみかを判定する。"""
    return not (body or "").strip()


def is_trivial(body: str | None) -> bool:
    """短い定型の承認だけで構成された本文を判定する。"""
    text = (body or "").strip()
    return bool(text and len(text) <= 40 and _APPROVAL_RE.fullmatch(text))


def is_reference_only(body: str | None) -> bool:
    """URL以外に本文がないコメントを判定する。"""
    text = (body or "").strip()
    return bool(text and _URL_RE.sub("", text).strip(" \t\r\n<>[](){}.,、。:：") == "")


def should_exclude_empty_review_body(body: str | None, review_id: str, review_ids_with_comments: set[str]) -> bool:
    """行コメントを伴うレビューの空の総評レコードはコメント母集団から除く。"""
    return is_empty(body) and review_id in review_ids_with_comments


def normalize() -> int:
    rows = []
    for path in Path("data/raw/pr").glob("*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        pr = payload["pr"]
        review_states = {
            str(item.get("comment", item)["id"]): item.get("comment", item).get("state")
            for item in payload["comments"]
            if item.get("kind") == "review_body"
            and item.get("comment", item).get("id") is not None
        }
        review_ids_with_comments = {
            str(item.get("comment", item).get("pull_request_review_id"))
            for item in payload["comments"]
            if item.get("kind") == "review_comment"
            and item.get("comment", item).get("pull_request_review_id") is not None
        }
        thread_history = {}
        for item in payload["comments"]:
            kind = item.get("kind") if isinstance(item, dict) and "comment" in item else None
            comment = item.get("comment", item) if isinstance(item, dict) else item
            kind = kind or ("review_comment" if "path" in comment else "issue_comment")
            author = comment.get("user", {}).get("login", "")
            if author.lower() not in TEACHERS:
                continue
            body = comment.get("body") or ""
            comment_review_id = comment.get("pull_request_review_id")
            review_id = str(comment_review_id) if comment_review_id is not None else (
                str(comment["id"]) if kind == "review_body" else None
            )
            if kind == "review_body" and should_exclude_empty_review_body(body, str(comment["id"]), review_ids_with_comments):
                continue
            thread_id = str(comment.get("in_reply_to_id", comment["id"]))
            context = thread_history.get(thread_id, [])[-5:]
            rows.append({"comment_id": str(comment["id"]), "kind": kind, "author": author, "created_at": comment.get("created_at"), "body": body, "html_url": comment.get("html_url"), "repo": pr["repository_url"].rsplit("/", 1)[-1], "pr_number": pr["number"], "pr_title": pr["title"], "pr_author": pr.get("user", {}).get("login"), "path": comment.get("path"), "line": comment.get("line"), "diff_hunk": comment.get("diff_hunk"), "thread_id": thread_id, "thread_context": json.dumps(context, ensure_ascii=False), "language": _language(comment.get("path")), "problem_no": _problem_no(pr["title"], comment.get("path")), "review_id": review_id, "review_state": review_states.get(review_id) if review_id is not None else None, "is_trivial": is_trivial(body), "is_empty": is_empty(body), "is_reference_only": is_reference_only(body)})
            thread_history.setdefault(thread_id, []).append({"author": author, "body": body})
    Path("data/interim").mkdir(parents=True, exist_ok=True)
    pd.DataFrame(rows).to_parquet("data/interim/comments.parquet", index=False)
    return len(rows)


def _problem_no(title: str, path: str | None) -> str | None:
    match = re.match(r"\s*(\d+)", title) or re.match(r"\s*(\d+)", Path(path or "").name)
    return match.group(1) if match else None


def _language(path: str | None) -> str | None:
    extension = Path(path or "").suffix.lstrip(".").lower()
    return extension or None
