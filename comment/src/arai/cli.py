"""arai CLI。"""

import json
from pathlib import Path

import pandas as pd
import typer
import yaml

from .analyze import report as run_report
from .classify import classify as run_classify
from .collect import collect as run_collect
from .normalize import normalize as run_normalize
from .taxonomy import create_taxonomy
from .validate import validate as run_validate

app = typer.Typer(help="arai60 講師コメント傾向分析")


@app.command()
def collect(dry_run: bool = typer.Option(False, "--dry-run")):
    prs, calls = run_collect(dry_run)
    typer.echo(f"PR数={prs} 必要API呼び出し数見積={calls}")


@app.command()
def normalize():
    typer.echo(f"正規化コメント数={run_normalize()}")


@app.command()
def taxonomy():
    typer.echo(f"taxonomy SHA-256={create_taxonomy()}")


@app.command()
def classify(pilot: int = typer.Option(None, "--pilot"), all_comments: bool = typer.Option(False, "--all"), stratified_sample: int = typer.Option(None, "--stratified-sample"), wait_for_reset: bool = typer.Option(False, "--wait-for-reset")):
    if sum((pilot is not None, all_comments, stratified_sample is not None)) != 1:
        raise typer.BadParameter("--pilot N、--all、--stratified-sample N のいずれか1つを指定してください")
    count, cost = run_classify(pilot, all_comments=all_comments, stratified_sample=stratified_sample, wait_for_reset=wait_for_reset)
    typer.echo(f"分類件数={count} 概算費用USD={cost:.4f}")
    if pilot is not None:
        from .classify import pilot_metrics

        metrics = pilot_metrics()
        typer.echo(f"pilot有効結果={metrics['classified_count']}/{metrics['pilot_count']} 未完了={metrics['incomplete_results']} JSON成功率={metrics['parse_success_rate']:.3f} schema違反={metrics['schema_violations']} 空系evidence={metrics['empty_evidence']} 本文引用率={metrics['evidence_substring_rate']:.3f} other率={metrics['other_rate']:.3f} 最大L2率={metrics['max_l2_rate']:.3f} 未使用L2={metrics['unused_l2']}/{metrics['l2_count']}")
        if metrics["passed"]:
            typer.echo("パイロット基準: 合格")
        else:
            typer.echo("パイロット基準: 不合格（taxonomy統合案の検討が必要）")
@app.command("sample-gold")
def sample_gold():
    output = Path("data/gold/gold.csv")
    if output.exists():
        existing = pd.read_csv(output, dtype=str)
        if {"human_primary", "human_labels"} <= set(existing.columns):
            typer.echo(f"既存goldを保持（{len(existing)} 件）。人手列は変更しません")
            return
    source = pd.read_parquet("data/interim/comments.parquet")
    labels_path = Path("data/labeled/labels.jsonl")
    if not labels_path.exists():
        raise typer.BadParameter("分類結果がありません")
    results = {}
    for line in labels_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            record = json.loads(line)
            if record.get("status") == "no_content":
                continue
            results[record["comment_id"]] = record["result"].get("primary", "other")
    source["primary"] = source["comment_id"].astype(str).map(results)
    source = source.dropna(subset=["primary"])
    source["period"] = pd.qcut(pd.to_datetime(source["created_at"], utc=True).astype("int64"), q=3, labels=False, duplicates="drop")
    size = int(yaml.safe_load(Path("config.yaml").read_text(encoding="utf-8"))["validate"]["gold_size"])
    sample_parts = []
    for _, group in source.groupby(["author", "primary", "period"], observed=True):
        take = min(len(group), max(1, round(size * len(group) / len(source))))
        sample_parts.append(group.sample(n=take, random_state=60))
    sample = pd.concat(sample_parts).drop_duplicates("comment_id") if sample_parts else source.head(0)
    if len(sample) > size:
        sample = sample.sample(n=size, random_state=60)
    if len(sample) < size:
        remaining = source.loc[~source["comment_id"].isin(sample["comment_id"])]
        sample = pd.concat([sample, remaining.sample(n=min(size - len(sample), len(remaining)), random_state=61)])
    sample = sample.head(size)
    output.parent.mkdir(parents=True, exist_ok=True)
    columns = ["comment_id", "html_url", "author", "body", "diff_hunk"]
    for human_col in ("human_primary", "human_labels"):
        if human_col not in sample:
            sample[human_col] = ""
    sample[columns + ["human_primary", "human_labels"]].to_csv(output, index=False)
    typer.echo(f"goldサンプル件数={len(sample)}")


@app.command()
def validate():
    run_validate()


@app.command()
def report():
    run_report()
