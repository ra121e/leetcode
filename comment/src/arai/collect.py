"""GitHub上の講師コメントを取得する。"""

import json
import re
import time
from datetime import date, timedelta
from pathlib import Path

from .github_client import GitHubClient


def split_weeks(start: date, end: date):
    current = start
    while current <= end:
        stop = min(current + timedelta(days=6), end)
        yield current, stop
        current = stop + timedelta(days=1)


def collect(dry_run: bool = False) -> tuple[int, int]:
    import yaml

    config = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))["collect"]
    end = date.fromisoformat(config["until"]) if config["until"] else date.today()
    start = date.fromisoformat(config["since"])
    client = GitHubClient()
    prs: dict[str, dict] = {}
    search_count = 0
    cache_path = Path("data/interim/search_cache.jsonl")
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    search_cache = {}
    if cache_path.exists():
        for line in cache_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                item = json.loads(line)
                search_cache[item["query"]] = item["items"]

    def save_search(query: str, items: list[dict]) -> None:
        search_cache[query] = items
        with cache_path.open("a", encoding="utf-8") as file:
            file.write(json.dumps({"query": query, "items": items}, ensure_ascii=False) + "\n")

    def search_range(user: str, qualifier: str, first: date, last: date):
        nonlocal search_count
        query = f"type:pr {qualifier}:{user} created:{first}..{last}"
        if query in search_cache:
            return search_cache[query]
        response = client.get("/search/issues", {"q": query, "per_page": 100})
        search_count += 1
        result = response.json()
        if result["total_count"] > 1000:
            if first == last:
                raise RuntimeError("1日あたり1000件を超えた検索期間を分割できません")
            midpoint = first + (last - first) // 2
            found = search_range(user, qualifier, first, midpoint) + search_range(user, qualifier, midpoint + timedelta(days=1), last)
            save_search(query, found)
            return found
        found = list(result.get("items", []))
        for page in range(2, (result["total_count"] + 99) // 100 + 1):
            time.sleep(2.05)
            page_result = client.get("/search/issues", {"q": query, "per_page": 100, "page": page}).json()
            search_count += 1
            found.extend(page_result.get("items", []))
        save_search(query, found)
        return found

    for user in config["users"]:
        for qualifier in config["qualifiers"]:
            for first, last in split_weeks(start, end):
                before_searches = search_count
                for pr in search_range(user, qualifier, first, last):
                    prs[pr["html_url"]] = pr
                if search_count > before_searches:
                    time.sleep(2.05)
                if search_count and search_count % 50 == 0:
                    Path("STATUS.md").write_text(f"# Phase A 進捗\n\n- 検索API呼び出し: {search_count} 件\n- PR候補: {len(prs)} 件\n- 次にやること: GitHub検索の継続。\n", encoding="utf-8")
    output = Path("data/raw/pr")
    if not dry_run:
        output.mkdir(parents=True, exist_ok=True)
    pattern = re.compile(config["repo_name_regex"])
    selected = [pr for pr in prs.values() if pattern.search(pr["repository_url"].rsplit("/", 1)[-1])]
    excluded = [pr for pr in prs.values() if pr not in selected]
    if not dry_run:
        Path("data/interim").mkdir(parents=True, exist_ok=True)
        with Path("data/interim/excluded_prs.csv").open("w", encoding="utf-8") as file:
            file.write("url,title\n")
            for pr in excluded:
                file.write(json.dumps(pr["html_url"], ensure_ascii=False) + "," + json.dumps(pr["title"], ensure_ascii=False) + "\n")
        for index, pr in enumerate(selected, start=1):
            repo = pr["repository_url"].removeprefix("https://api.github.com/repos/")
            number = pr["number"]
            target = output / (repo.replace("/", "__") + f"__{number}.json")
            if target.exists():
                continue
            parts = []
            for endpoint, kind in ((f"/repos/{repo}/pulls/{number}/comments", "review_comment"), (f"/repos/{repo}/issues/{number}/comments", "issue_comment"), (f"/repos/{repo}/pulls/{number}/reviews", "review_body")):
                page = 1
                while True:
                    rows = client.get(endpoint, {"per_page": 100, "page": page}).json()
                    parts.extend({"kind": kind, "comment": item} for item in rows)
                    if len(rows) < 100:
                        break
                    page += 1
            target.write_text(json.dumps({"pr": pr, "comments": parts}, ensure_ascii=False), encoding="utf-8")
            if index % 25 == 0:
                Path("STATUS.md").write_text(f"# Phase A 進捗\n\n- PR詳細取得: {index}/{len(selected)} 件\n- 次にやること: PR詳細取得の継続。\n", encoding="utf-8")
    return len(selected), search_count + 3 * len(selected)
