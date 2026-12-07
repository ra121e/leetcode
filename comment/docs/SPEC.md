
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
   **各クエリの結果は、1クエリ1ファイルで `data/raw/search/{user}__{qualifier}__{from}_{to}.json` に保存する。**
   保存済みのクエリは再実行しない(途中で止まっても、続きから始める)。
   進捗(完了した期間数/全体)を `STATUS.md` に一定数ごとに1行追記する。
2. 絞り込み(PR詳細の取得より前に行う): 検索結果のリポジトリ名が `repo_name_regex` に合うPRだけを残す。
   絞り込み後の件数と、除外したリポジトリの上位20件(件数つき)を `STATUS.md` に書く。
   除外したPRは `data/interim/excluded_prs.csv` に出す(取りこぼし確認用)。
3. 絞り込み後のPRごとに次の3つを `per_page=100` で全ページ取得し、`data/raw/pr/{owner}__{repo}__{n}.json` に保存する
   (ETagで条件付きリクエスト。取得済みは再取得しない)。
   - `GET /repos/{o}/{r}/pulls/{n}/comments`(行コメント)
   - `GET /repos/{o}/{r}/issues/{n}/comments`(PR会話)
   - `GET /repos/{o}/{r}/pulls/{n}/reviews`(レビュー本文)
   スレッド文脈のため、講師以外のコメントも含めてPR全体を保存する。
4. `--dry-run`: 検索結果のPR数、絞り込み後のPR数、必要なAPI呼び出し数の見積もりだけを出して終了する。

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
| is_empty | 本文が空または空白のみ。` ```suggestion ` ブロックだけのコメントは中身があるので is_empty にしない。行コメントだけのレビューの空のレビュー本文は、ここで除く |
| review_id, review_state | 行コメントが属するレビューのIDと状態(APPROVED / COMMENTED / CHANGES_REQUESTED)。除外した空の総評のレコードから、`review_id` で結合して付ける。指摘の強さ(§12)の材料にする |

## 6. コードブック (`arai taxonomy`)
方針: 分類基準は、収集したコメントから帰納する。典型コメント集は参考資料で、上位区分名と見出し名を借りるだけ。
1. 帰納: trivial を除く講師コメントから `taxonomy.sample_size` 件を、人 × 期間で層化してランダム抽出する。
   分類用モデルに、20件ずつまとめて(1リクエストに20件、コメントIDをキーにしたJSON配列で)、
   「何に着目したコメントか」を短い日本語フレーズ(`point`)で書かせる(自由記述)。リクエスト数を抑えるため。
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
- **空のコメントは分類しない**: `is_empty` の行はAPIに送らず、`status: no_content` として `labels.jsonl` に書く(集計から除く)。
  「未入力」「該当なし」を表すラベルは、taxonomy に作らない。taxonomy のサンプルからも空のコメントを除く。
- **根拠は本文から**: `evidence` は、本文からの引用(20字以内)にする。本文にないことを根拠にしない。判断できなければ `other`。
  既定の逃げ先のラベル(特定のL2を低い確信度で付ける)を作らない。
- **出力の検証**: 出力は固定スキーマ(`is_substantive`, `labels[{id, confidence}]`, `primary`, `evidence`)で検証する。
  `primary` は `labels` の中にあること。違反は最大2回まで再試行し、それでも違反なら `parse_status: failed` で記録する
  (`other` にして済ませない)。違反の件数を `STATUS.md` に書く。
- `provider` は実際の提供元(`gemini` など)を記録する。
- 基準表(taxonomy)はシステムプロンプトに入れ、プロンプトキャッシュとバッチAPIを使う。
- 保存: `data/labeled/labels.jsonl` に追記。キーは `(comment_id, taxonomy_hash, prompt_version, provider, model)`。
  同じキーは再実行しない。途中で失敗したバッチは再開できるようにする。
- `--pilot N`: 先頭ではなくランダムに N 件。`--all`: 全件。
  `--stratified-sample N`: 人 × 期間 × 言語で層化して N 件(1日のリクエスト数の上限に収めたいときに使う)。
  実行前に、必要リクエスト数(対象件数 ÷ batch_size)と、`rpd` に対する必要日数を表示する。
  `rpd` は、APIが429で返した上限の値を読み取れれば `config.yaml` に反映する(読み取れなければ手で設定する)。
- リクエストのまとめ方: `classifier.batch_size`(1リクエストあたりのコメント数。初期値1)。
  1日のリクエスト数に上限がある(無料枠など)ときは5〜10にする。出力は comment_id をキーにしたJSON配列で、
  件数とIDが一致しなければ、そのリクエスト全体を破棄して再実行する(部分採用しない)。
  batch_size を変えたときは、pilot の100件で batch_size=1 との主ラベルの一致率を `STATUS.md` に書く。
- 長時間の運転: `--wait-for-reset` は、日次上限(rpd)に達しても終了せず、1時間ごとに再試行して待つ
  (最長 `max_wait_hours`、初期値72)。`--max-requests-per-day` の初期値は rpd-20。
  待機中も、進捗を `logs/` のファイルに残し、止められても再実行で続きから始められるようにする。
- コストガード: 件数が `max_comments_per_run` を超える、または価格が設定済みで見積もりが
  `max_estimated_cost_usd` を超えるなら、実行せず停止する。実行前に見積もり(件数、概算トークン)を必ず表示する。
- パイロット基準(すべて満たすこと。JSONが読めるかだけでは合格にしない):
  スキーマ違反 0件(§7の出力の検証)、空でないコメントで証拠文が「空・未入力」系のもの 0件、
  証拠文が本文の部分文字列である割合 ≥ 70%、`other` 率 ≤ 40%、最大のL2が全体の35%以下、
  ラベルが一度も付かないL2が全体の半分以下。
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

## 12. 知識化(強さの評価・原則・ルーブリック)
目的: 全コメントの分析結果から、(1) 指摘の強さの5段階評価、(2) 一段抽象的な「意識付け(原則)」、
(3) VS Codeで自分のコードを評価するためのルーブリック、を作って維持する。分類(§7)と検証(§8)のあとに行う。

### 12.1 コメントごとの追加項目(§7の出力スキーマに足す)
| 項目 | 内容 |
|---|---|
| `point` | 何に着目したか(短い名詞句)。§6の帰納で使ったものと同じ形式 |
| `force` | 語気の強さ 1〜5(下の基準) |
| `force_cue` | 強さの根拠になった語句を本文から20字以内で抜き出す |
| `kind` | fix_required / recommend / alternative / question / reference / approval |
| `scope` | general(どの問題にも通じる) / algorithm(解法の考え方) / problem_specific(その問題だけ) |
| `mechanical` | 機械で検出できるならツールの規則名のヒント(例: 空白、未使用変数)。無ければ null |
`force` の基準: 5=修正しないと受け入れられない・基本的な誤り(バグ・未定義動作・オーバーフローなど)・断定や「常識」扱い /
4=理由つきの強い推奨・同じ指摘の繰り返し / 3=推奨・方針の提示 / 2=選択肢やトレードオフの提示、好みの可能性を明示 /
1=感想・軽い疑問・参考情報の共有。講師の文体は柔らかいので、語尾だけで強さを決めない(基準は `taxonomy.yaml` の隣に置く)。

### 12.2 集約
1. **指摘(issue)**: 全コメントの `point` を埋め込み(ローカルの多言語モデルでよい)→ 階層クラスタリング →
   クラスタごとに、代表5件から名前を付ける(LLM)。目安は50〜150個。`scope = problem_specific` が大半のクラスタは、
   ルーブリックの対象から外す(分析には残す)。
2. **原則(principle)**: 指摘を8〜15個の「意識付け」に統合する(LLM)。入力は指摘名・件数・代表例、出力は
   原則名・一文の意識付け・所属する指摘。**根拠のコメントIDが5件未満の原則は作らない。**
3. **強さ(指摘ごと)**: `n_learners`(指摘を受けた学習者=PR作成者の数)、`n_comments`、人別の件数、
   `mean_force`、`share_force_ge4`、`review_state` の分布(CHANGES_REQUESTED の割合など)、初出と最後の日付、同じ学習者への再指摘の数、典型コメント集との対応(参考)。
   `score = 0.5 * pct_rank(n_learners) + 0.5 * (mean_force - 1) / 4`。
   5段階は `score` の閾値 [0.2, 0.4, 0.6, 0.8] で決める(configで変更可)。`n_learners < 5` は最大2段階に抑えて「少数」と印を付ける。
   原則の強さは、所属する指摘の `n_comments` による加重平均。
4. **検証**: `gold.csv` に `human_force` の列を足し、`force` との順位相関(Spearman)を出す(初期基準 0.5以上)。
   原則への割り当ては、20件を人が確認する(正しい割り当て 85%以上)。

### 12.3 成果物(`knowledge/`)
- `rubric.yaml`: 機械可読。原則→指摘の階層。各指摘に id、規則(一文)、理由、強さ、`mechanical`、対象言語、根拠コメントID。
- `rubric.md`: AIに読ませる要約版。**4,000トークン以内**。強さ3以上の指摘だけ。各指摘に、規則、理由、
  短い良い例と悪い例、検出方法(機械/AI判断)を書く。
- `evidence/{issue_id}.jsonl`: 根拠コメントのID、URL、コード断片(**ローカルのみ・gitignore**。他人のコードを含むため)。
- `lint/`: 機械で検出できる規則の設定(言語別。例: ruff、clang-format、clang-tidy)。言語は `config.yaml` の `review.languages`。
- `VERSION`: 生成日時、コメント数、taxonomyのハッシュ、使ったモデル。再生成したら旧版を `knowledge/archive/` に残す。

### 12.4 VS Codeでの使い方
- `.github/prompts/arai-review.prompt.md` を作り、「`knowledge/rubric.md` を読み、対象のファイルを評価する。
  出力は強さの高い順の表で、列は 該当行・原則・指摘・修正案・根拠のコメントURL。
  `rubric.md` に無い観点は『参考(ルーブリック外)』として別枠に書く」と指示する。
- 機械で検出できる規則は、`lint/` の設定でフォーマッタとリンターに任せる(AIのトークンを使わない)。
- 任意: `arai review <file>` で、ファイルと `rubric.md` をLLMに渡して同じ形式で出力する。
- 評価はあくまで、収集した講師2名の指摘に基づく。出力の先頭に「根拠: 講師2名の指摘N件(期間)」を書く。
