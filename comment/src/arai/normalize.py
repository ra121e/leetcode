"""取得データを講師コメント単位に正規化する。"""

import json
import re
from pathlib import Path

import pandas as pd

TEACHERS = {"nodchip", "oda"}


def normalize() -> int:
    rows = []
    for path in Path("data/raw/pr").glob("*.json"):
        payload = json.loads(path.read_text(encoding="utf-8"))
        pr = payload["pr"]
        thread_history = {}
        for item in payload["comments"]:
            kind = item.get("kind") if isinstance(item, dict) and "comment" in item else None
            comment = item.get("comment", item) if isinstance(item, dict) else item
            kind = kind or ("review_comment" if "path" in comment else "issue_comment")
            author = comment.get("user", {}).get("login", "")
            if author.lower() not in TEACHERS:
                continue
            body = comment.get("body") or ""
            thread_id = str(comment.get("in_reply_to_id", comment["id"]))
            context = thread_history.get(thread_id, [])[-5:]
            rows.append({"comment_id": str(comment["id"]), "kind": kind, "author": author, "created_at": comment.get("created_at"), "body": body, "html_url": comment.get("html_url"), "repo": pr["repository_url"].rsplit("/", 1)[-1], "pr_number": pr["number"], "pr_title": pr["title"], "pr_author": pr.get("user", {}).get("login"), "path": comment.get("path"), "line": comment.get("line"), "diff_hunk": comment.get("diff_hunk"), "thread_id": thread_id, "thread_context": json.dumps(context, ensure_ascii=False), "language": _language(comment.get("path")), "problem_no": _problem_no(pr["title"], comment.get("path")), "is_trivial": bool(re.fullmatch(r"\s*(LGTM|ありがとうございます|👍|\+1)\s*", body, re.IGNORECASE))})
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
