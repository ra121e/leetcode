# 判断記録

- `uv` が環境に見つからないため、まず `uv` を利用可能にする手段を確認し、利用できなければPython標準コマンドで検証する。
- 分類taxonomyの人×期間層化で期間単位がSPECにないため、時間偏りを抑えやすい四半期単位で層化する。
- 取得済みPRファイルは再取得しない冪等規則を優先し、既存ファイルをスキップする。
- 検索処理も中断後に再開できるよう、今後の収集ではクエリ単位のPR検索結果を `data/interim/search_cache.jsonl` に保存する。
- 収集中の接続リセットは一時的な通信障害とみなし、GitHub API呼び出しを指数バックオフで最大6回再試行する。
- ユーザーの明示指示により、Google AI Studio GeminiのOpenAI互換APIホスト `generativelanguage.googleapis.com` を許可リストへ追加し、分類providerをGeminiへ切り替える。
- Gemini呼び出しは `GEMINI_API_KEY` とOpenAI互換 `base_url` を使い、無料枠等の未知のRPM制限に配慮して既定10 req/minで間隔制御する。429/5xx/通信障害はRetry-After尊重と指数バックオフで再試行する。
- モデル一覧では `gemini-2.5-flash` が表示されたが、実呼び出しは新規利用不可の404を返し、Gemini APIが `gemini-3.5-flash-lite` を推奨したためモデルを切り替える。
- Gemini全件分類中にfree-tier日次500リクエスト上限の429を確認。日次quotaを明示するエラーは解除まで24時間と扱い、60分超待機の停止条件として中断する。
