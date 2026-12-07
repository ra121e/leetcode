"""コメントから帰納した分類基準を作成する。"""

import hashlib
import json
import os
import re
from pathlib import Path

import pandas as pd
import yaml
from dotenv import load_dotenv

L1_DEFAULT = ["考え方", "自然なコード", "構文の意味と操作", "アーキテクチャと周辺知識", "発想", "コードの整え方"]


def _client(config):
    load_dotenv()
    if config["classifier"]["provider"] == "anthropic":
        import anthropic
        key = os.getenv("ANTHROPIC_API_KEY")
        if not key:
            raise RuntimeError("ANTHROPIC_API_KEY がありません")
        return "anthropic", anthropic.Anthropic(api_key=key), config["classifier"]["model"]
    from .classifier import OpenAICompatibleClassifier

    key_name = config["classifier"].get("api_key_env", "OPENAI_API_KEY")
    key = os.getenv(key_name)
    if not key:
        raise RuntimeError(f"{key_name} がありません")
    return "openai", OpenAICompatibleClassifier(config["classifier"]), config["classifier"]["model"]


def _ask(provider, client, model, prompt, max_tokens=500):
    if provider == "anthropic":
        result = client.messages.create(model=model, max_tokens=max_tokens, temperature=0, messages=[{"role": "user", "content": prompt}])
        text = "".join(part.text for part in result.content if getattr(part, "type", "") == "text")
    else:
        return client.complete_json(prompt, max_tokens=max_tokens)
    match = re.search(r"\{.*\}", text, re.DOTALL)
    return json.loads(match.group(0) if match else text)


def create_taxonomy() -> str:
    config = yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))
    out = Path("data/taxonomy/taxonomy.yaml")
    if out.exists() and "status: frozen" in out.read_text(encoding="utf-8"):
        raise RuntimeError("taxonomy.yaml は frozen のため上書きしません")
    frame = pd.read_parquet("data/interim/comments.parquet")
    frame = frame.loc[~frame["is_trivial"].fillna(False)].copy()
    frame["period"] = pd.to_datetime(frame["created_at"], utc=True).dt.to_period("Q").astype(str)
    sample_size = min(int(config["taxonomy"]["sample_size"]), len(frame))
    groups = frame.groupby(["author", "period"], observed=True, group_keys=False)
    sampled = groups.apply(lambda group: group.sample(frac=min(1.0, sample_size / len(frame)), random_state=60)).drop_duplicates("comment_id")
    if len(sampled) < sample_size:
        rest = frame.loc[~frame["comment_id"].isin(sampled["comment_id"])]
        sampled = pd.concat([sampled, rest.sample(n=sample_size - len(sampled), random_state=61)])
    sampled = sampled.head(sample_size)
    Path("data/taxonomy").mkdir(parents=True, exist_ok=True)
    points_file = Path("data/taxonomy/points.jsonl")
    points = {}
    if points_file.exists():
        points = {item["comment_id"]: item["point"] for item in map(json.loads, points_file.read_text(encoding="utf-8").splitlines()) if item}
    provider, client, model = _client(config)
    with points_file.open("a", encoding="utf-8") as writer:
        for _, row in sampled.iterrows():
            comment_id = str(row["comment_id"])
            if comment_id in points:
                continue
            answer = _ask(provider, client, model, "講師コメントが何に着目しているか、日本語の短いフレーズでpointとして記述してください。JSONのみ: {\"point\":\"...\"}\nコメント:\n" + str(row["body"]), 120)
            point = str(answer.get("point", "その他"))
            writer.write(json.dumps({"comment_id": comment_id, "point": point}, ensure_ascii=False) + "\n")
            writer.flush()
            points[comment_id] = point
            if len(points) % 25 == 0:
                Path("STATUS.md").write_text(f"# Phase A 進捗\n\n- taxonomy自由記述: {len(points)}/{sample_size} 件\n- 次にやること: 候補ラベル集約。\n", encoding="utf-8")
    ids = list(points)
    point_lines = "\n".join(f"{cid}: {points[cid]}" for cid in ids)
    reference = Path(config["taxonomy"].get("reference_md", ""))
    l1 = L1_DEFAULT
    headings = []
    if reference.is_file():
        for line in reference.read_text(encoding="utf-8").splitlines():
            match = re.match(r"^#{1,2}\s+(.+?)\s*$", line)
            if match:
                heading = re.sub(r"\s*\{#.*?\}\s*$", "", match.group(1)).strip()
                if heading not in {"各論", "目次", "はじめに"}:
                    headings.append(heading)
        if headings:
            l1 = [name for name in headings if name in L1_DEFAULT] or L1_DEFAULT
    prompt = ("下記pointを統合して20〜60個の候補ラベルを作成してください。各ラベルはlabel, description, parent(L1から選択), "
              "example_comment_ids(入力から最大2件)を持つJSON配列labelsで返す。L1: " + json.dumps(l1, ensure_ascii=False) +
              "\nJSONのみ。入力 point:\n" + point_lines)
    answer = _ask(provider, client, model, prompt, 6000)
    candidates = answer.get("labels", [])
    if not 20 <= len(candidates) <= 60:
        raise RuntimeError(f"taxonomy候補が仕様範囲外です: {len(candidates)} 件")
    labels = []
    for index, item in enumerate(candidates):
        parent = item.get("parent") if item.get("parent") in l1 else l1[0]
        parent_id = f"l1_{l1.index(parent)}"
        labels.append({"id": f"l2_{index + 1:02d}", "label": str(item.get("label", f"観点{index + 1}")), "parent": parent_id, "description": str(item.get("description", "")), "example_comment_ids": [str(x) for x in item.get("example_comment_ids", [])[:2]], "status": "draft"})
    for index, name in enumerate(l1):
        labels.insert(index, {"id": f"l1_{index}", "label": name, "parent": None, "description": f"{name}に関する着目点", "example_comment_ids": [], "status": "draft"})
    for key, desc in [("other", "既存の分類に当てはまらない"), ("bug", "バグや不具合の指摘"), ("question", "質問や確認"), ("reference_only", "資料やリンクへの誘導のみ"), ("approval", "賛同や承認")]:
        labels.append({"id": key, "label": key, "parent": None, "description": desc, "example_comment_ids": [], "status": "draft"})
    out.write_text(yaml.safe_dump({"labels": labels}, allow_unicode=True, sort_keys=False), encoding="utf-8")
    digest = hashlib.sha256(out.read_bytes()).hexdigest()
    rows = "\n".join(f"| {item['label']} | {item['parent'] or 'L1'} | {item['description']} |" for item in labels)
    Path("docs/taxonomy_report.md").write_text(f"# taxonomy report\n\n- ラベル数: {len(labels)}\n- SHA-256: `{digest}`\n- 参考見出し: {', '.join(headings) if headings else '既定のL1区分'}\n\n| ラベル | 上位区分 | 定義 |\n|---|---|---|\n{rows}\n", encoding="utf-8")
    return digest
