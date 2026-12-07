# SPEC — arai60 講師コメント傾向分析

## 1. 背景と入力
- 対象: 一般社団法人ソフトウェアエンジニアリング協会の LeetCode 練習会(2023年12月開始)のGitHub PR。
- 知りたいこと: 講師役 `nodchip` と `oda` のコメントの着目点の傾向(統計)。
- PRは参加者それぞれのアカウントのリポジトリに散在する(例: `mura0086/arai60`, `goto-untrapped/Arai60`,
  `Hurukawa2121/leetcode`, `rihib/leetcode`, `thonda28/leetcode`)。特定リポジトリの走査はしない。
  講師2名を起点に検索する。
- **コメントの取得元はGitHubのみ**。講師2名のアカウントを起点に、GitHub APIで2名の投稿を直接取り出す。
- 任意の参考資料: `data/input/典型コメント集.md`(典型コメント集のMarkdown書き出し。約6,300行。無くても動く)。
  - 作成者は小田啓太氏。大見出し: 考え方 / 自然なコード / 構文の意味と操作 / アーキテクチャと周辺知識 /
    発想 / コードの整え方 / 各論。
  - 中のコメント例は大半がDiscordへのリンクで、ログインが必要なため取得できない。リンクは辿らない。
  - 使い道は、分類基準の上位区分名と見出し名を借りることだけ(§6)。コメントの収集にも集計にも使わない。
  - 基準は小田氏の視点で作られている。nodchip氏のコメントで `other` が増える可能性があるため、
    `other` ラベルは必ず残し、人別の `other` 率を報告する。

## 2. ディレクトリ
プロジェクトのルートは `leetcode/comment/`(親の `leetcode/` には触れない)。
```
config.yaml  .env  AGENTS.md  STATUS.md
data/input/  data/raw/  data/interim/  data/taxonomy/  data/labeled/  data/gold/
src/arai/{config,github_client,collect,normalize,taxonomy,classify,validate,analyze,cli}.py
tests/  reports/  docs/{SPEC.md,DECISIONS.md}
```
`data/` と `.env` は gitignore。

## 3. config.yaml(初期値)
```yaml
collect:
  users: [nodchip, oda]
  qualifiers: [reviewed-by, commenter]
  since: "2023-12-01"
  until: null              # null = 実行日
  repo_name_regex: "(?i)(arai60|leetcode)"
classifier:
  provider: anthropic      # anthropic | openai
  model: claude-sonnet-5-5 # providerに合わせて変更
  price_per_mtok_in: null  # 設定されたときだけコストを見積もる
  price_per_mtok_out: null
  max_labels: 3
limits:
  max_comments_per_run: 20000
  max_estimated_cost_usd: 20
taxonomy:
  sample_size: 300
  reference_md: data/input/典型コメント集.md   # 任意。無ければ既定の上位区分名を使う
validate:
  gold_size: 150
  min_kappa_primary_l1: 0.6
  min_run_to_run_agreement: 0.85
  max_other_rate_overall: 0.25
  max_other_rate_per_author: 0.35
```

## 4. 収集 (`arai collect`)
1. 検索: `GET /search/issues?q=type:pr {qualifier}:{user} created:{from}..{to}`
   を users × qualifiers × 週単位の期間で実行し、PR一覧を和集合にする。
   `total_count > 1000` の期間は半分に分割して再取得する(1クエリ1000件の上限対策)。
   検索は毎分30件以下に抑える。
2. PRごとに次の3つを `per_page=100` で全ページ取得し、`data/raw/pr/{owner}__{repo}__{n}.json` に保存する
   (ETagで条件付きリクエスト。取得済みは再取得しない)。
   - `GET /repos/{o}/{r}/pulls/{n}/comments`(行コメント)
   - `GET /repos/{o}/{r}/issues/{n}/comments`(PR会話)
   - `GET /repos/{o}/{r}/pulls/{n}/reviews`(レビュー本文)
   スレッド文脈のため、講師以外のコメントも含めてPR全体を保存する。
3. `--dry-run`: 検索結果のPR数と、必要なAPI呼び出し数の見積もりだけを出して終了する。
4. 練習会のPRか: リポジトリ名が `repo_name_regex` に合うもの。合わないPRは
   `data/interim/excluded_prs.csv` に出し、件数を `STATUS.md` に書く(取りこぼし確認用)。

## 5. 正規化 (`arai normalize`)
講師2名の投稿だけを `data/interim/comments.parquet` に出す。1行=1コメント。
| 列 | 内容 |
|---|---|
| comment_id, kind | ID、種別(review_comment / issue_comment / review_body) |
| author, created_at, body, html_url | 投稿者、日時、本文、URL |
| repo, pr_number, pr_title, pr_author | リポジトリ、PR番号、PRタイトル、PR作成者 |
| path, line, diff_hunk | ファイル、行、コメント箇所のコード |
| thread_id, thread_context | スレッドID、直前までの投稿(author, body)を最大5件 |
| language | 拡張子から推定(.py/.cpp/.java/.go/.rs/.ts/.js/.md ほか) |
| problem_no | PRタイトルまたはパスの先頭の数字(例 `2. Add Two Numbers` → 2)。無ければ空 |
| is_trivial | 「LGTM」「ありがとうございます」「👍」など定型のみ。URLだけのコメントは trivial にしない |

## 6. コードブック (`arai taxonomy`)
方針: 分類基準は、収集したコメントから帰納する。典型コメント集は参考資料で、上位区分名と見出し名を借りるだけ。
1. 帰納: trivial を除く講師コメントから `taxonomy.sample_size` 件を、人 × 期間で層化してランダム抽出する。
   分類用モデルに、1件ずつ「何に着目したコメントか」を短い日本語フレーズ(`point`)で書かせる(自由記述)。
2. 集約: `point` をまとめて、候補ラベル20〜60個にする。各候補に定義(1〜2文)と代表コメントID(2件)を付ける。
3. 上位区分(L1): 参考mdがあれば大見出し6個(考え方 / 自然なコード / 構文の意味と操作 /
   アーキテクチャと周辺知識 / 発想 / コードの整え方。「各論」は問題名ごとの整理なので除く)。
   無ければ同じ6個を既定として使う。候補ラベルをL1に割り当てて、L2とする。
   参考mdの見出しと意味が近い候補は、その見出し名をラベル名に採用し、対応表を `docs/taxonomy_report.md` に出す。
4. 追加ラベル: `other`(どれにも当たらない)、`bug`(バグ・不具合の指摘)、`question`(質問・確認)、
   `reference_only`(資料やリンクへの誘導のみ)、`approval`(賛同・承認)。
5. 出力: `data/taxonomy/taxonomy.yaml`(id, label, parent, description, example_comment_ids, status: draft|frozen)と
   `docs/taxonomy_report.md`(ラベル数、対応表、代表例)。`status: frozen` のファイルは上書きしない。
   バージョンはファイル内容のsha256で管理する。
6. 参考mdの読み取りは見出しの名前だけ(目次、導入部、各論は除く。`{#...}` アンカーは削る)。本文やリンクは使わない。

## 7. 分類 (`arai classify`)
- 1コメントごとに、複数ラベル(最大 `max_labels`)と主ラベルを付ける。出力はスキーマ指定のJSON
  (ツール呼び出し/構造化出力)。`temperature=0`。
  ```json
  {"is_substantive": true,
   "labels": [{"id": "...", "confidence": 0.0}],
   "primary": "...",
   "evidence": "根拠を60字以内で",
   "new_label_suggestion": null}
  ```
- 入力: コメント本文、diff_hunk、thread_context、language、problem_no。講師名は渡さない(人による偏りを避ける)。
- 基準表(taxonomy)はシステムプロンプトに入れ、プロンプトキャッシュとバッチAPIを使う。
- 保存: `data/labeled/labels.jsonl` に追記。キーは `(comment_id, taxonomy_hash, prompt_version, provider, model)`。
  同じキーは再実行しない。途中で失敗したバッチは再開できるようにする。
- `--pilot N`: 先頭ではなくランダムに N 件。`--all`: 全件。
- コストガード: 件数が `max_comments_per_run` を超える、または価格が設定済みで見積もりが
  `max_estimated_cost_usd` を超えるなら、実行せず停止する。実行前に見積もり(件数、概算トークン)を必ず表示する。
- パイロット基準: JSONの解析成功率 ≥ 99%、`other` 率 ≤ 40%、ラベルが一度も付かないL2が全体の半分以下。
  満たさないときは、taxonomyの統合案(L2を減らす)を `docs/DECISIONS.md` に書いて、自動で1回だけ作り直す
  (`status: draft` のときのみ)。それでも満たさなければ停止。

## 8. 検証 (`arai sample-gold` / `arai validate`)
- `sample-gold`: `gold_size` 件を、author × 主ラベル(L1) × 期間(3分位)で層化抽出する。
  列: comment_id, html_url, author, body, diff_hunk, `human_primary`, `human_labels`(空欄)。
  AIのラベルは含めない(人が先入観なくラベルを付けるため)。
- `validate`: 次を計算して `reports/validation.md` に出す。
  - 主ラベルの一致: L1とL2それぞれのCohenのκ、混同行列
  - 複数ラベル: ラベルごとの precision / recall / F1
  - 安定性: ランダム200件を同じ設定で再分類したときの主ラベル一致率(`min_run_to_run_agreement`)
  - 偏り: 全体と人別の `other` 率
  - 合格: κ(L1) ≥ `min_kappa_primary_l1`、一致率、`other` 率の各基準をすべて満たす
  - 不合格時: 誤分類が多いラベルの組と実例を出し、統合案を提案する

## 9. 集計 (`arai report`)
- 集計単位: コメント件数ベースと、ラベル付与ベースの両方。trivial は除いた集計と含めた集計を併記する。
- 軸: 人別 / L1・L2別 / 言語別 / 問題番号帯別 / 月別 / スレッドの最初のコメントか返信か。
- 人別の差: ブートストラップ(1000回)で95%信頼区間を付け、L1の分布差は順列検定で確認する。
- 出力: `reports/tables/*.csv`、`reports/figures/*.png`、`reports/summary.md`(日本語)。
  summary には、データの範囲(期間・PR数・コメント数)、除外した数、基準の偏り(小田氏の視点で作られている点)、
  検証の結果を必ず書く。個々の参加者の評価はしない。引用は短い断片とURLだけにする。
- 未検証のときは先頭に "UNVALIDATED" を書く。

## 10. テスト
- 固定データ: `mura0086/arai60` の PR #10。講師のコメントとして次の3件が収集結果に含まれること。
  - oda: 1970942846、1983240238(行コメント)
  - nodchip: 1973071593(行コメント)
  - 実データの取得テストは `@pytest.mark.network` を付け、取得済みJSONを `tests/fixtures/` に保存して
    オフラインでも走るテストを別に用意する。
- 単体テスト: 週の期間分割(1000件超で二分)、正規化(problem_no、language、is_trivial)、
  参考mdの見出し名抽出(目次の除外、各論の除外)、参考mdが無い場合の既定L1、labels.jsonl の冪等性。

## 11. 技術
Python 3.11以上、uv、httpx、tenacity、pydantic、typer、pandas、pyarrow、scikit-learn、matplotlib、
python-dotenv、PyYAML、pytest、ruff。分類用に `anthropic` と `openai` のどちらも使える薄い抽象層
(`Classifier` インターフェース)を作る。
