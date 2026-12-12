# 入試英文法解析システム

入試の英文法・語法・英作文を小問単位で解析し、統一JSONをローカルSQLiteに登録・検索するシステムです。「英文法・英作文 統一JSON変換AI」1.0.0の出力と、既存の英文法DBの両方に対応しています。

## 自作サンプルで試す

[uv](https://docs.astral.sh/uv/getting-started/installation/) をインストールし、リポジトリのルートから実行します。既定のPythonは3.12です。

```sh
uv sync --locked
uv run --locked python -m grammar_system --db local/demo.db init
uv run --locked python -m grammar_system --db local/demo.db import examples
uv run --locked streamlit run app.py
```

ブラウザーで、サイドバーの「SQLite DB のパス」に `local/demo.db` を入力すると自作問題を検索できます。初めて使うパスでは、画面から空のDBを作成することもできます。

## 問題を解析して登録する

1. 「英文法・英作文 統一JSON変換AI」に原資料を渡し、対象の小問を指定します。リポジトリに同梱した [Codex用スキル](plugin/skills/analyze-item/SKILL.md) でも、互換形式で分析できます。Codexでこのリポジトリを開き、プラグインディレクトリの「入試英文法解析」から同梱プラグインを選択できます。[ローカルプラグインの設定方法](https://developers.openai.com/plugins/build/plugins)
2. ローカルアプリの「JSON取込」で、回答を貼り付けるか、JSON・Markdown・テキストファイルを選択します。回答に複数の `json` コードブロックがあれば、小問ごとに読み込みます。
3. 原資料と解答に照らして内容を確認し、「新規登録」を実行します。入力形式、文IDの参照、空所位置、正答ラベルをチェックしてから、全件を一括登録します。
4. 「検索・閲覧」で問題と解説を確認し、必要に応じてJSONを書き出します。「JSON編集」から設問・解答・子要素を含むJSON全文を更新できます。

解析はプラグインで行い、アプリは受け取ったJSONをローカルで検証・保存します。アプリとCLIの利用にAPIキーは不要です。

## 既存DBを使う

プロジェクトの `db/grammar_items.db` を既定で開きます。別のDBを開く場合は画面のDBパス、環境変数 `GRAMMAR_DB_PATH`、またはCLIの `--db` を使います。初めて新版で更新するときは、必要に応じて更新前のDBを手元にバックアップしてください。

既存の正規化テーブルを使い続けます。管理用の列は新版で初めて登録・編集したときに追加されます。従来の保存形式で扱っていなかったJSON内の選択問題ID・誤りID・文法ポイントIDなどは、読み出し時に既存行の順序や番号から組み立てます。新版で取り込んだ問題は、入力時のID・配列順・文構造分析の英文を保持します。

## CLI

下の例では既定DBを使います。別のDBを使う場合は、サブコマンドより前に `--db パス` を指定してください。

```sh
uv run --locked python -m grammar_system validate local/analysis.md
uv run --locked python -m grammar_system import local/analysis.md
uv run --locked python -m grammar_system search --keyword 時制 --type multiple_choice
uv run --locked python -m grammar_system export 問題ID --output local/item.json
uv run --locked python -m grammar_system replace 問題ID local/item.json
uv run --locked python -m grammar_system delete 問題ID
```

同じ問題IDの再登録はエラーになります。既存問題の修正には `replace` を使います。詳細は `uv run --locked python -m grammar_system --help` で確認できます。

## GitHub公開時のデータの扱い

Gitの追跡対象は、アプリ、CLI、プラグイン用スキル、互換スキーマ、テスト、自作サンプルです。実データを含むDB、過去問資料、既存の分析JSON、作業用出力はローカルに置きます。私用の入力や書き出しには、Gitで無視される `local/` または `exports/` を使ってください。

```sh
git ls-files
uv run --locked python -m unittest discover -s tests -v
```

ローカルGitから新規のGitHubリポジトリを作成する手順は、[GitHub Docs](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github?platform=mac) を参照してください。

## ライセンス

本リポジトリのアプリ、CLI、同梱プラグインとスキル、互換スキーマ、テスト、`examples/` の自作サンプルは [MIT License](LICENSE) で提供します。

利用者が取り込む入試過去問、第三者の資料、既存のデータベースや解析JSONなどに、このライセンスによる利用許諾は及びません。取り込んだ素材を出力に含める場合も、元の素材に適用される条件に従ってください。
