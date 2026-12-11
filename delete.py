"""Legacy entry point for deleting grammar items."""

import argparse

from grammar_system.__main__ import main


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="文法DBから問題を削除")
    parser.add_argument("item_ids", nargs="+")
    parser.add_argument("-d", "--db-path")
    args = parser.parse_args()
    database = ["--db", args.db_path] if args.db_path else []
    raise SystemExit(main([*database, "delete", *args.item_ids]))
