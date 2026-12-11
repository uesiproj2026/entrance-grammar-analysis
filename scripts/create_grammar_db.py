"""Legacy entry point for importing a JSON directory."""

import argparse
import sqlite3
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from grammar_system import storage
from grammar_system.contract import read_inputs


def main():
    parser = argparse.ArgumentParser(description="統一JSONから文法DBに登録")
    parser.add_argument("input_dir", type=Path)
    parser.add_argument("db_path", nargs="?")
    args = parser.parse_args()
    try:
        documents = read_inputs([args.input_dir])
        path = storage.db_path(args.db_path)
        storage.initialize(path)
        number = storage.import_items(path, documents)
        print(f"{number} 件を登録しました。DB: {path}")
    except (ValueError, OSError, sqlite3.Error, OverflowError) as error:
        parser.exit(1, f"エラー: {error}\n")


if __name__ == "__main__":
    main()
