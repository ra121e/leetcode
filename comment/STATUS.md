# 停止理由

Gemini APIが `generate_content_free_tier_requests` の日次500リクエスト上限超過をHTTP 429で返した。日次quotaの解除は60分を超えるため、AGENTS.mdの停止条件に従って全件分類を停止。

## 再開に必要な人の作業

翌日のquota resetまで待つか、Gemini APIのbilling/上限を引き上げてから `uv run arai classify --all` を再開する。`labels.jsonl` はtaxonomy/provider/modelごとに追記・重複スキップするため、既存結果を保持したまま再開可能。

## Phase A 進捗

- collect: 完了。PR 3,067件、除外484件、rawファイル3,067件。
- normalize: 完了。講師コメント13,930件。
- taxonomy: 完了。point 300件からL1 6 / L2 26 / special 5、計37ラベル。SHA-256 `72faf3b528a90c21f6bc15ff281e7d229de636d0aa1cfd6b16bcd42f2c411c0e`。
- pilot: 合格。JSON解析成功率1.000、other率0.160、未使用L2 8/26。
- all分類: quota停止時点で `data/labeled/labels.jsonl` 148行（pilot 100件と全件分類の追加48件）。Geminiの429応答はdaily free-tier limit 500を明示。
- Gemini設定: `gemini-3.5-flash-lite`、OpenAI互換endpoint、10 req/min、Retry-After/指数バックオフ。API費用単価は未設定。
- テスト: `uv run pytest -q`: 8 passed。`uv run ruff check .`: All checks passed。
- 再開地点: quota/billingを利用可能にした後 `uv run arai classify --all`。完了後 `arai sample-gold` を実行しPhase A人手ゲートで停止。
