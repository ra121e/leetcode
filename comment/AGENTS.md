# AGENTS.md — arai60 レビューコメント傾向分析

## 目的
コーディング練習会(arai60)のGitHub PRで、講師役2名(GitHubアカウント `nodchip`, `oda`)が
どの点に着目してコメントしているかを、全件収集→分類→検証→集計して統計的にまとめる。
コメントの取得元は **GitHubのみ**(講師2名のアカウントを起点にGitHub APIで直接取得する)。
このディレクトリは `leetcode/comment/`。

## 最初にやること
`docs/SPEC.md` を読む。仕様の正は SPEC.md。このファイルは実行ルールだけを書く。

## 再開(利用上限やアカウント切り替えで中断したあと)
- 新しいセッションでは、最初に `STATUS.md` と `docs/DECISIONS.md` を読む。完了済みの段階をやり直さない。
- `STATUS.md` の「次にやること」から続ける。`STATUS.md` が古いと思われるときは、`data/` の中のファイルの有無と件数で
  どこまで終わっているかを確かめてから続ける。
- 収集と分類は、進捗をファイルに残し、再実行すると続きから始まるようにする(SPECの冪等の規則)。
  長い処理は、一定件数ごとに `STATUS.md` へ進捗を1行書く。処理の途中で止められても、ここから再開できるようにする。

## 自律実行のルール
- ユーザーに質問せず、下の「段階」を最後まで自走する。判断に迷ったら SPEC に従い、
  SPEC にないことは安全側(破壊的でない・安い・やり直せる)で決め、理由を `docs/DECISIONS.md` に1行追記する。
- 停止してよいのは「停止条件」に当てはまるときだけ。
- 各段階の終わりに `STATUS.md` を更新する(実行したコマンド、件数、成功/失敗、次にやること)。
- 実行していない結果・件数・指標を書かない。数字は必ずコマンドの出力から転記する。

## 段階とゲート
Phase A(自動)
1. スケルトン作成(uv, pyproject, `src/arai/`, `tests/`, `config.yaml`, `.gitignore`, `.env.example`)
2. PR #10(mura0086/arai60)の固定データで収集→正規化のテストを通す(SPEC「テスト」参照)
3. `arai collect --dry-run` で件数見積もり → `arai collect` → `arai normalize`
4. `arai taxonomy`(収集したコメントから着目点の分類基準を帰納して `taxonomy.yaml` 生成。
   `data/input/典型コメント集.md` は任意の参考資料で、見出し名の対応づけにだけ使う。無くても進める)
5. `arai classify --pilot 100`。合格基準(SPEC「パイロット基準」)を満たしたら次へ
6. `arai classify --all`(コストガードを通ったときだけ)
7. `arai sample-gold` で `data/gold/gold.csv` を作る → **ここで停止(人手ゲート)**
   `STATUS.md` に「gold.csv の `human_primary` / `human_labels` 列を人が埋めたら再開」と書く

Phase B(人がgold.csvを埋めたあと、再開の指示で実行)
8. `arai validate` → 合格基準を満たすか判定
9. `arai report`(不合格なら "UNVALIDATED" を明記したうえで作成し、原因と改善案を `STATUS.md` に書く)

## 停止条件
- 認証情報(`GITHUB_TOKEN`、分類用APIキー)が無い、または401が続く
- レート制限の解除まで60分を超える待ちが必要
- テストが3回修正しても通らない
- コストガード超過(SPEC「コストガード」)
- 上記Phase Aの人手ゲート
停止するときは `STATUS.md` の先頭に「停止理由」と「再開に必要な人の作業」を書く。

## 守ること
- 作業はこのディレクトリ(`leetcode/comment/`)の中だけ。親の `leetcode/` にあるユーザー自身の解答ファイルなどは
  読んでも書き換えてもいけない(読む必要もない)。
- `.env` の中身をログ・STATUS・コミットに出さない。`data/` と `.env` は gitignore。`git push` はしない。
- アクセスしてよい外部ホスト: `api.github.com`、PyPI、分類用APIのホスト、`generativelanguage.googleapis.com`。
  Discordはログインが必要なので取得を試みない。典型コメント集の中のDiscordリンクやGitHubリンクは辿らない
  (コメントの収集は講師アカウント起点の検索だけで行う)。
- GitHub APIはレート制限を守る(検索は毎分30件以下)。リトライは指数バックオフ。
- `data/gold/gold.csv` の人手の列は絶対に上書きしない。
- 各段階は冪等にする(再実行しても同じ結果、取得済みは再取得しない)。
- コードの識別子は英語、コメントとドキュメントは日本語。

## トークンを節約する(Copilotの利用枠を使い切らないため)
- コマンド出力は必ず絞る(`| tail -n 30`、`| head -n 30`、件数だけ出す)。生のJSONやコメント本文を端末に大量に出さない。
- ファイルは必要な範囲だけ読む。`data/raw/` の中身を `cat` しない(件数・先頭数行・`jq` の絞り込みで確認する)。
- 同じ内容を何度も読み直さない。分かったことは `STATUS.md` と `docs/DECISIONS.md` に短く書き、それを頼りにする。
- 1回の作業で会話が長くなってきたら(目安: 段階を1つ終えたとき)、`STATUS.md` を最新にして、
  新しいセッションで続けられる状態にしてから「ここで一度セッションを切ってよい」と書いて止まる。

## コマンド
```
uv sync
uv run arai --help
uv run pytest -q
uv run ruff check .
```
