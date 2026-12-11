"""Command-line interface for the local grammar database."""

import argparse
import sqlite3
import sys
from pathlib import Path

from . import storage
from .contract import DocumentError, format_json, read_inputs, validate


def run(args):
    path = storage.db_path(args.db)
    match args.command:
        case "init":
            storage.initialize(path)
            print(f"DB: {path}")
        case "validate":
            documents = read_inputs(args.inputs)
            print(f"検証済み: {len(documents)} 件")
        case "import":
            count = storage.import_items(path, read_inputs(args.inputs))
            print(f"{count} 件を登録しました。DB: {path}")
        case "search":
            rows = storage.search(
                path, keyword=args.keyword, rg_tags=args.rg, limit=args.limit,
                year=args.year, source_exam=args.source, problem_type=args.type,
                level_tag=args.level, grammar_main_topic=args.topic,
            )
            print(format_json(rows))
        case "export":
            document = storage.read_item(path, args.item_id)
            try:
                validate(document)
            except DocumentError as error:
                print(f"既存データの形式検証: {error}", file=sys.stderr)
            output = format_json(document) + "\n"
            if args.output:
                with args.output.open("x", encoding="utf-8") as file:
                    file.write(output)
            else:
                print(output, end="")
        case "replace":
            documents = read_inputs([args.input])
            if len(documents) != 1:
                raise DocumentError("編集用の入力には問題を1件だけ含めてください。")
            storage.replace_item(path, args.item_id, documents[0])
            print(f"{args.item_id} を更新しました。")
        case "delete":
            if not args.yes:
                print(f"DB: {path}\n削除対象: {', '.join(args.item_ids)}")
                if input("削除するには yes と入力してください: ").strip().lower() != "yes":
                    print("削除を中止しました。")
                    return
            storage.delete_items(path, args.item_ids)
            print("削除しました。")


def main(argv=None):
    parser = argparse.ArgumentParser(description="入試英文法解析システム")
    parser.add_argument("-d", "--db", help="SQLite DB のパス。既定値は GRAMMAR_DB_PATH または db/grammar_items.db")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("init", help="空のDBを初期化")
    commands.add_parser("validate", help="JSONまたはプラグイン回答を検証").add_argument("inputs", nargs="+")
    commands.add_parser("import", help="新規問題を一括登録").add_argument("inputs", nargs="+")
    search = commands.add_parser("search", help="問題を検索")
    search.add_argument("--keyword", default="")
    search.add_argument("--year")
    search.add_argument("--source")
    search.add_argument("--type")
    search.add_argument("--level")
    search.add_argument("--topic")
    search.add_argument("--rg", action="append", default=[])
    search.add_argument("--limit", type=int, choices=range(1, 201), default=50, metavar="1..200")
    export = commands.add_parser("export", help="問題1件をJSONに書き出す")
    export.add_argument("item_id")
    export.add_argument("-o", "--output", type=Path)
    replace = commands.add_parser("replace", help="既存問題のJSONを更新")
    replace.add_argument("item_id")
    replace.add_argument("input", type=Path)
    delete = commands.add_parser("delete", help="既存問題を削除")
    delete.add_argument("item_ids", nargs="+")
    delete.add_argument("-y", "--yes", action="store_true", help="確認を省略")

    args = parser.parse_args(argv)
    try:
        run(args)
    except (ValueError, OSError, sqlite3.Error, OverflowError, EOFError) as error:
        print(f"エラー: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
