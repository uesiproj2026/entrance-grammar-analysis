"""Store unified JSON in the existing normalized SQLite database."""

import json
import os
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from .contract import ROOT, validate

DEFAULT_DB = ROOT / "db" / "grammar_items.db"
SCHEMA_SQL = Path(__file__).with_name("schema.sql")
FILTERS = ("year", "level_tag", "problem_type", "grammar_main_topic", "source_exam")

# These columns were absent from the original DB. NULL identifies existing rows
# that need a fallback when reconstructed as JSON.
ADDED_COLUMNS = {
    "grammar_choice_questions": {"unified_choice_id": "INTEGER", "correct_labels_json": "TEXT"},
    "grammar_error_items": {"unified_error_id": "INTEGER"},
    "grammar_points": {"unified_gp_id": "INTEGER"},
    "grammar_sentence_analysis": {"analysis_text": "TEXT"},
}
CHILD_TABLES = (
    "grammar_sentence_analysis", "grammar_points", "grammar_error_items",
    "grammar_blank_items", "grammar_choice_questions", "grammar_sentences",
    "grammar_item_tags", "grammar_item_subtopics", "grammar_wrong_choice_reasons",
    "grammar_followup_questions",
)
META_COLUMNS = (
    "source_exam", "year", "question_number", "level_tag", "difficulty",
    "grammar_main_topic", "cefr_level", "note_for_db",
)
QUESTION_COLUMNS = (
    "problem_type", "instructions_jp", "instructions_en", "context_before", "context_after",
)


class StorageError(ValueError):
    """The requested database operation could not be completed."""


def db_path(path=None):
    return Path(path or os.environ.get("GRAMMAR_DB_PATH") or DEFAULT_DB).expanduser().resolve()


@contextmanager
def connect(path, *, mode="ro"):
    connection = sqlite3.connect(f"{db_path(path).as_uri()}?mode={mode}", uri=True)
    try:
        connection.row_factory = sqlite3.Row
        connection.execute("PRAGMA foreign_keys = ON")
        with connection:
            yield connection
    finally:
        connection.close()


def _check_db(conn):
    if not conn.execute(
        "SELECT 1 FROM sqlite_master WHERE type = 'table' AND name = 'grammar_items'"
    ).fetchone():
        raise StorageError("入試英文法DBが初期化されていません。")


def initialize(path):
    path = db_path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    with connect(path, mode="rwc") as conn:
        tables = {row[0] for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name NOT LIKE 'sqlite_%'"
        )}
        if tables:
            _check_db(conn)
            return
        conn.executescript("BEGIN IMMEDIATE;\n" + SCHEMA_SQL.read_text(encoding="utf-8"))


def _prepare_write(conn):
    conn.execute("BEGIN IMMEDIATE")
    _check_db(conn)
    for table, added in ADDED_COLUMNS.items():
        columns = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})")}
        for column, kind in added.items():
            if column not in columns:
                conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {kind}")


def _insert(conn, table, values):
    columns = ", ".join(values)
    placeholders = ", ".join("?" for _ in values)
    return conn.execute(
        f"INSERT INTO {table} ({columns}) VALUES ({placeholders})", tuple(values.values())
    ).lastrowid


def _delete_children(conn, item_id):
    for child, fk, parent in (
        ("grammar_gp_rg_tags", "gp_id", "grammar_points"),
        ("grammar_blank_options", "blank_id", "grammar_blank_items"),
        ("grammar_choice_options", "choice_id", "grammar_choice_questions"),
    ):
        conn.execute(
            f"DELETE FROM {child} WHERE {fk} IN (SELECT id FROM {parent} WHERE item_id = ?)",
            (item_id,),
        )
    for table in CHILD_TABLES:
        conn.execute(f"DELETE FROM {table} WHERE item_id = ?", (item_id,))


def _write_item(conn, document, *, replacing=False):
    meta = document["meta"]
    item_id = meta["item_id"]
    question = document["question"]
    analysis = document["analysis"]
    answer = analysis["answer_analysis"]
    teaching = analysis["teaching_notes"]
    model = question["model_answer"]
    parent = {
        **{column: meta[column] for column in META_COLUMNS},
        **{column: question[column] for column in QUESTION_COLUMNS},
        "model_answer_en": model["answer_en"],
        "model_answer_jp": model["answer_jp"],
        "answer_correct_summary_jp": answer["correct_answer_summary_jp"],
        "answer_correct_summary_en": answer["correct_answer_summary_en"],
        "answer_difficulty_reason_jp": answer["difficulty_reason_jp"],
        "teaching_instructional_focus_jp": teaching["instructional_focus_jp"],
        "teaching_recommended_step_jp": teaching["recommended_step_jp"],
    }

    def child(table, **values):
        return _insert(conn, table, {"item_id": item_id, **values})

    if replacing:
        assignments = ", ".join(f"{column} = ?" for column in parent)
        conn.execute(
            f"UPDATE grammar_items SET {assignments} WHERE item_id = ?",
            (*parent.values(), item_id),
        )
        _delete_children(conn, item_id)
    else:
        child("grammar_items", **parent)
    for tag in meta["tags"]:
        child("grammar_item_tags", tag=tag)
    for topic in meta["grammar_sub_topics"]:
        child("grammar_item_subtopics", sub_topic=topic)

    sentence_ids = {
        entry["s_id"]: child("grammar_sentences", **entry)
        for entry in question["sentence_list"]
    }
    for blank in question["blank_items"]:
        blank_row = child(
            "grammar_blank_items", blank_label=blank["blank_id"],
            sentence_id=sentence_ids[blank["sentence_id"]],
            expected_answer=blank["expected_answer"], answer_length_hint=blank["answer_length_hint"],
            **blank["position_info"],
        )
        for option in blank["options"]:
            _insert(conn, "grammar_blank_options", {"blank_id": blank_row, **option})
    for choice in question["choice_items"]:
        correct_labels = choice["correct_labels"]
        choice_row = child(
            "grammar_choice_questions", unified_choice_id=choice["choice_id"],
            question_text=choice["question_text"], correct_labels_json=json.dumps(correct_labels),
        )
        for option in choice["options"]:
            _insert(conn, "grammar_choice_options", {
                "choice_id": choice_row, **option, "is_correct": int(option["label"] in correct_labels),
            })
    for error in question["error_items"]:
        child(
            "grammar_error_items", unified_error_id=error["error_id"],
            sentence_id=sentence_ids[error["sentence_id"]], error_span_text=error["error_span_text"],
            correct_span_text=error["correct_span_text"], is_multiple_errors=int(error["is_multiple_errors"]),
        )
    for position, point in enumerate(analysis["grammar_points"], start=1):
        focus = point["focus_expression"]
        start, end = focus["token_range"] or (None, None)
        point_row = child(
            "grammar_points", gp_index=position, unified_gp_id=point["gp_id"],
            label_jp=point["label_jp"], label_en=point["label_en"],
            sentence_id=sentence_ids[focus["sentence_id"]], focus_text=focus["text"],
            token_start=start, token_end=end, explanation_jp=point["explanation_jp"],
            explanation_en=point["explanation_en"],
            typical_errors_json=json.dumps(point["typical_errors"], ensure_ascii=False),
            related_points_json=json.dumps(point["related_grammar_points"]),
        )
        for tag in point["rg_tags"]:
            _insert(conn, "grammar_gp_rg_tags", {"gp_id": point_row, "rg_tag": tag})
    for entry in analysis["sentence_analysis"]:
        child(
            "grammar_sentence_analysis", sentence_id=sentence_ids[entry["sentence_id"]],
            analysis_text=entry["text"], clause_structure=entry["clause_structure"],
            rg_sentence_tags_json=json.dumps(entry["rg_sentence_tags"]), notes_jp=entry["notes_jp"],
        )
    labels = {
        option["label"]
        for entry in question["choice_items"] + question["blank_items"]
        for option in entry["options"]
    }
    for reason in answer["why_other_choices_wrong_jp"]:
        prefix, separator, _ = reason.replace("：", ":", 1).partition(":")
        label = prefix if separator and prefix in labels else None
        child("grammar_wrong_choice_reasons", choice_label=label, reason_jp=reason)
    for follow_up in teaching["follow_up_questions_jp"]:
        child("grammar_followup_questions", question_text_jp=follow_up)


def import_items(path, documents):
    """Register a batch atomically. Existing item IDs require the edit entry point."""
    documents = list(documents)
    item_ids = set()
    for document in documents:
        validate(document)
        item_id = document["meta"]["item_id"]
        if item_id in item_ids:
            raise StorageError(f"入力に同じ問題IDが複数あります: {item_id}")
        item_ids.add(item_id)
    if not documents:
        raise StorageError("登録対象の問題がありません。")
    with connect(path, mode="rw") as conn:
        _prepare_write(conn)
        for document in documents:
            item_id = document["meta"]["item_id"]
            if conn.execute("SELECT 1 FROM grammar_items WHERE item_id = ?", (item_id,)).fetchone():
                raise StorageError(f"登録済みの問題IDです: {item_id}")
            _write_item(conn, document)
    return len(documents)


def replace_item(path, item_id, document, *, expected=None):
    validate(document)
    if item_id != document["meta"]["item_id"]:
        raise StorageError("編集対象の問題IDは変更できません。")
    with connect(path, mode="rw") as conn:
        _prepare_write(conn)
        current = _read_item(conn, item_id)
        if expected is not None and current != expected:
            raise StorageError("別の操作で問題が更新されました。再読込してから編集してください。")
        _write_item(conn, document, replacing=True)


def delete_items(path, item_ids):
    with connect(path, mode="rw") as conn:
        conn.execute("BEGIN IMMEDIATE")
        _check_db(conn)
        for item_id in dict.fromkeys(item_ids):
            _delete_children(conn, item_id)
            cursor = conn.execute("DELETE FROM grammar_items WHERE item_id = ?", (item_id,))
            if cursor.rowcount == 0:
                raise StorageError(f"問題IDが見つかりません: {item_id}")


def _read_item(conn, item_id):
    row = conn.execute("SELECT * FROM grammar_items WHERE item_id = ?", (item_id,)).fetchone()
    if row is None:
        raise StorageError(f"問題IDが見つかりません: {item_id}")

    def children(table, fk="item_id", value=item_id):
        return [
            dict(child) for child in conn.execute(
                f"SELECT * FROM {table} WHERE {fk} = ? ORDER BY id", (value,)
            )
        ]

    def strings(record, names):
        return {name: record[name] if record[name] is not None else "" for name in names}

    sentences = children("grammar_sentences")
    sentence_ids = {entry["id"]: entry["s_id"] for entry in sentences}
    sentence_text = {entry["id"]: entry["text"] for entry in sentences}
    question = {
        **strings(row, QUESTION_COLUMNS),
        "sentence_list": [
            {"s_id": entry["s_id"], **strings(entry, ("text", "jp_translation"))}
            for entry in sentences
        ],
        "blank_items": [{
            "blank_id": blank["blank_label"] or "",
            "sentence_id": sentence_ids.get(blank["sentence_id"]),
            "position_info": {key: blank[key] for key in ("char_start", "char_end")},
            **strings(blank, ("expected_answer", "answer_length_hint")),
            "options": [strings(option, ("label", "text")) for option in
                        children("grammar_blank_options", "blank_id", blank["id"])],
        } for blank in children("grammar_blank_items")],
        "choice_items": [],
        "error_items": [{
            "error_id": error.get("unified_error_id") if error.get("unified_error_id") is not None else index,
            "sentence_id": sentence_ids.get(error["sentence_id"]),
            **strings(error, ("error_span_text", "correct_span_text")),
            "is_multiple_errors": bool(error["is_multiple_errors"]),
        } for index, error in enumerate(children("grammar_error_items"), start=1)],
        "model_answer": {"answer_en": row["model_answer_en"] or "", "answer_jp": row["model_answer_jp"] or ""},
    }
    for index, choice in enumerate(children("grammar_choice_questions"), start=1):
        choice_options = children("grammar_choice_options", "choice_id", choice["id"])
        saved_labels = choice.get("correct_labels_json")
        local_id = choice.get("unified_choice_id")
        question["choice_items"].append({
            "choice_id": local_id if local_id is not None else index,
            "question_text": choice["question_text"] or "",
            "options": [strings(option, ("label", "text")) for option in choice_options],
            "correct_labels": json.loads(saved_labels) if saved_labels is not None else [
                option["label"] or "" for option in choice_options if option["is_correct"]
            ],
        })

    grammar_points = []
    for point in children("grammar_points"):
        local_id = point.get("unified_gp_id")
        token_range = [point["token_start"], point["token_end"]]
        grammar_points.append({
            "gp_id": local_id if local_id is not None else (point["gp_index"] or point["id"]),
            **strings(point, ("label_jp", "label_en", "explanation_jp", "explanation_en")),
            "rg_tags": [tag["rg_tag"] for tag in children("grammar_gp_rg_tags", "gp_id", point["id"])],
            "focus_expression": {
                "sentence_id": sentence_ids.get(point["sentence_id"]),
                "text": point["focus_text"] or "",
                "token_range": [] if token_range == [None, None] else token_range,
            },
            "typical_errors": json.loads(point["typical_errors_json"] or "[]"),
            "related_grammar_points": json.loads(point["related_points_json"] or "[]"),
        })

    reasons = []
    for reason in children("grammar_wrong_choice_reasons"):
        label = reason["choice_label"]
        explanation = reason["reason_jp"] or ""
        if label and not explanation.startswith((f"{label}:", f"{label}：")):
            explanation = f"{label}：{explanation}"
        reasons.append(explanation)

    return {
        "meta": {
            "item_id": item_id, **strings(row, META_COLUMNS),
            "grammar_sub_topics": [entry["sub_topic"] for entry in children("grammar_item_subtopics")],
            "tags": [entry["tag"] for entry in children("grammar_item_tags")],
        },
        "question": question,
        "analysis": {
            "grammar_points": grammar_points,
            "sentence_analysis": [{
                "sentence_id": sentence_ids.get(entry["sentence_id"]),
                "text": entry["analysis_text"] if entry.get("analysis_text") is not None
                        else sentence_text.get(entry["sentence_id"], ""),
                "clause_structure": entry["clause_structure"] or "",
                "rg_sentence_tags": json.loads(entry["rg_sentence_tags_json"] or "[]"),
                "notes_jp": entry["notes_jp"] or "",
            } for entry in children("grammar_sentence_analysis")],
            "answer_analysis": {
                "correct_answer_summary_jp": row["answer_correct_summary_jp"] or "",
                "correct_answer_summary_en": row["answer_correct_summary_en"] or "",
                "why_other_choices_wrong_jp": reasons,
                "difficulty_reason_jp": row["answer_difficulty_reason_jp"] or "",
            },
            "teaching_notes": {
                "instructional_focus_jp": row["teaching_instructional_focus_jp"] or "",
                "recommended_step_jp": row["teaching_recommended_step_jp"] or "",
                "follow_up_questions_jp": [
                    entry["question_text_jp"] or "" for entry in children("grammar_followup_questions")
                ],
            },
        },
    }


def read_item(path, item_id):
    with connect(path) as conn:
        conn.execute("BEGIN")
        _check_db(conn)
        return _read_item(conn, item_id)


def filter_values(path):
    with connect(path) as conn:
        _check_db(conn)
        values = {
            column: [row[0] for row in conn.execute(
                f"SELECT DISTINCT {column} FROM grammar_items WHERE {column} != '' ORDER BY {column}"
            )]
            for column in FILTERS
        }
        values["rg_tags"] = [row[0] for row in conn.execute(
            "SELECT DISTINCT rg_tag FROM grammar_gp_rg_tags WHERE rg_tag != '' ORDER BY rg_tag"
        )]
    return values


def search(path, *, keyword="", rg_tags=(), limit=50, **filters):
    conditions, params = [], []
    for column in FILTERS:
        if value := filters.get(column):
            conditions.append(f"gi.{column} = ?")
            params.append(value)
    if rg_tags:
        placeholders = ", ".join("?" for _ in rg_tags)
        conditions.append(f"""
            EXISTS (SELECT 1 FROM grammar_points gp JOIN grammar_gp_rg_tags tag ON tag.gp_id = gp.id
                    WHERE gp.item_id = gi.item_id AND tag.rg_tag IN ({placeholders}))
        """)
        params.extend(rg_tags)
    if keyword:
        columns = (
            "item_id", "source_exam", "grammar_main_topic", "instructions_jp", "instructions_en",
            "model_answer_en", "model_answer_jp", "answer_correct_summary_jp", "teaching_instructional_focus_jp",
        )
        matches = [f"instr(lower(gi.{key}), lower(?)) > 0" for key in columns]
        params.extend([keyword] * len(columns))
        for table, fields in (
            ("grammar_sentences", ("text", "jp_translation")),
            ("grammar_points", ("explanation_jp", "explanation_en", "focus_text")),
            ("grammar_item_tags", ("tag",)),
            ("grammar_item_subtopics", ("sub_topic",)),
        ):
            fields_sql = " OR ".join(f"instr(lower(child.{key}), lower(?)) > 0" for key in fields)
            matches.append(f"EXISTS (SELECT 1 FROM {table} child WHERE child.item_id = gi.item_id AND ({fields_sql}))")
            params.extend([keyword] * len(fields))
        conditions.append("(" + " OR ".join(matches) + ")")
    where = "WHERE " + " AND ".join(conditions) if conditions else ""
    with connect(path) as conn:
        _check_db(conn)
        return [dict(row) for row in conn.execute(
            f"""
            SELECT item_id, source_exam, year, question_number, level_tag, grammar_main_topic, problem_type
            FROM grammar_items gi {where}
            ORDER BY year DESC, source_exam, question_number, item_id
            LIMIT ?
            """,
            (*params, limit),
        )]
