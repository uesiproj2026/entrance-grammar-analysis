"""Parse and validate exam-grammar-json 1.0.0 documents."""

import json
import re
from pathlib import Path

from jsonschema import validators

ROOT = Path(__file__).resolve().parent.parent
SCHEMA_PATH = ROOT / "plugin" / "skills" / "analyze-item" / "references" / "schema.json"
SCHEMA = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
VALIDATOR = validators.validator_for(SCHEMA)(SCHEMA)
INPUT_EXTENSIONS = {".json", ".md", ".txt"}
FENCE = re.compile(r"^[ \t]*(`{3,}|~{3,})(.*)$")


class DocumentError(ValueError):
    """An item could not be parsed or validated."""


def _unique_keys(pairs):
    obj = {}
    for key, value in pairs:
        if key in obj:
            raise DocumentError(f"キー {key!r} が重複しています。")
        obj[key] = value
    return obj


def _invalid_constant(token):
    raise DocumentError(f"{token} はJSONの値として使えません。")


def parse_json(text):
    try:
        return json.loads(
            text.removeprefix("\ufeff"),
            object_pairs_hook=_unique_keys,
            parse_constant=_invalid_constant,
        )
    except json.JSONDecodeError as error:
        raise DocumentError(f"JSON {error.lineno}行 {error.colno}列: {error.msg}") from error


def format_json(document):
    return json.dumps(document, ensure_ascii=False, indent=2)


def _unique_index(items, key, location):
    values = {}
    for index, item in enumerate(items):
        value = item[key]
        if value in values:
            raise DocumentError(f"{location}[{index}].{key}: {value!r} が重複しています。")
        values[value] = item
    return values


def _check_range(start, end, location, maximum=None):
    if (
        any(value < 0 or (maximum is not None and value > maximum)
            for value in (start, end) if value is not None)
        or (start is not None and end is not None and start > end)
    ):
        raise DocumentError(f"{location}: 0始まり・終端除外の範囲を確認してください。")


def validate(document):
    for error in VALIDATOR.iter_errors(document):
        raise DocumentError(f"{error.json_path}: {error.message}")

    if not document["meta"]["item_id"].strip():
        raise DocumentError("meta.item_id: 問題IDを入力してください。")
    question = document["question"]
    analysis = document["analysis"]
    sentences = _unique_index(question["sentence_list"], "s_id", "question.sentence_list")

    def sentence(ref, location):
        sid = ref["sentence_id"]
        if sid not in sentences:
            raise DocumentError(f"{location}.sentence_id: 文ID {sid} が見つかりません。")
        return sentences[sid]

    for name, key in (("blank_items", "blank_id"), ("choice_items", "choice_id"), ("error_items", "error_id")):
        _unique_index(question[name], key, f"question.{name}")

    for index, blank in enumerate(question["blank_items"]):
        location = f"question.blank_items[{index}]"
        text = sentence(blank, location)["text"]
        _unique_index(blank["options"], "label", f"{location}.options")
        pos = blank["position_info"]
        _check_range(pos["char_start"], pos["char_end"], f"{location}.position_info", len(text))

    for index, choice in enumerate(question["choice_items"]):
        location = f"question.choice_items[{index}]"
        options = _unique_index(choice["options"], "label", f"{location}.options")
        if any(label not in options for label in choice["correct_labels"]):
            raise DocumentError(f"{location}.correct_labels: 選択肢に存在するラベルを指定してください。")

    for index, error in enumerate(question["error_items"]):
        sentence(error, f"question.error_items[{index}]")

    _unique_index(analysis["grammar_points"], "gp_id", "analysis.grammar_points")
    for index, point in enumerate(analysis["grammar_points"]):
        focus = point["focus_expression"]
        location = f"analysis.grammar_points[{index}].focus_expression"
        sentence(focus, location)
        if focus["token_range"]:
            _check_range(*focus["token_range"], f"{location}.token_range")

    for index, entry in enumerate(analysis["sentence_analysis"]):
        sentence(entry, f"analysis.sentence_analysis[{index}]")
    return document


def parse_documents(text, *, json_only=False):
    """Read one raw JSON object or the JSON blocks in a plugin response."""
    text = text.removeprefix("\ufeff")
    if json_only or text.lstrip().startswith(("{", "[")):
        sources = [text]
    else:
        sources = list(_json_blocks(text))
    if not sources:
        raise DocumentError("JSONオブジェクトまたは json コードブロックが見つかりません。")
    documents = []
    for index, source in enumerate(sources, start=1):
        try:
            documents.append(validate(parse_json(source)))
        except DocumentError as error:
            raise DocumentError(f"問題 {index}: {error}") from error
    return documents


def _json_blocks(text):
    fence, language = "", ""
    body = []
    for line in text.split("\n"):
        line = line.removesuffix("\r")
        match = FENCE.match(line)
        if not fence:
            if match:
                fence, language = match[1], match[2].strip().lower()
        elif match and match[1].startswith(fence) and not match[2].strip():
            if language == "json":
                yield "\n".join(body)
            fence, language, body = "", "", []
        elif language == "json":
            body.append(line)
    if fence and language == "json":
        raise DocumentError("末尾の json コードブロックが閉じていません。")


def read_inputs(paths):
    documents = []
    for path in paths:
        path = Path(path)
        candidates = sorted(
            entry for entry in path.iterdir()
            if entry.is_file() and entry.suffix.lower() in INPUT_EXTENSIONS
        ) if path.is_dir() else [path]
        if not candidates:
            raise DocumentError(f"{path}: 取込対象のファイルがありません。")
        for candidate in candidates:
            try:
                documents.extend(parse_documents(
                    candidate.read_text(encoding="utf-8"),
                    json_only=candidate.suffix.lower() == ".json",
                ))
            except (DocumentError, OSError, UnicodeError) as error:
                raise DocumentError(f"{candidate}: {error}") from error
    return documents
