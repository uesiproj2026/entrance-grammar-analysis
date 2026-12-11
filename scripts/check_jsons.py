"""Legacy entry point for validating grammar JSON files."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from grammar_system.__main__ import main

if __name__ == "__main__":
    raise SystemExit(main(["validate", *(sys.argv[1:] or [str(ROOT / "grammar_json")])]))
