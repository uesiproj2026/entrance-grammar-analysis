import copy
import json
import os
import sqlite3
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from grammar_system import storage
from grammar_system.contract import ROOT, DocumentError, format_json, parse_documents, read_inputs, validate

EXAMPLE = ROOT / "examples" / "tense-choice.json"


class ContractTests(unittest.TestCase):
    def test_plugin_reply(self):
        item, = read_inputs([EXAMPLE])
        second = copy.deepcopy(item)
        second["meta"]["item_id"] = "DEMO_TENSE_02"
        reply = f"分析結果\n\n```json\n{format_json(item)}\n```\n\n```json\n{format_json(second)}\n```"
        self.assertEqual(parse_documents(reply.replace("\n", "\r\n")), [item, second])
        with self.assertRaisesRegex(DocumentError, "閉じていません"):
            parse_documents(reply + "\n```json\n{")

    def test_invalid_json_and_refs(self):
        with self.assertRaisesRegex(DocumentError, "重複"):
            parse_documents('{"meta": {}, "meta": {}}', json_only=True)
        item, = read_inputs([EXAMPLE])
        with self.subTest("sentence id"):
            changed = copy.deepcopy(item)
            changed["analysis"]["grammar_points"][0]["focus_expression"]["sentence_id"] = 99
            with self.assertRaisesRegex(DocumentError, "文ID 99"):
                validate(changed)
        with self.subTest("choice label"):
            changed = copy.deepcopy(item)
            changed["question"]["choice_items"][0]["correct_labels"] = ["G"]
            with self.assertRaisesRegex(DocumentError, "correct_labels"):
                validate(changed)
        with self.subTest("incorrect coordinate"):
            item["question"]["blank_items"] = [{
                "blank_id": "A", "sentence_id": 3, "position_info": {"char_start": 10, "char_end": 2},
                "expected_answer": "", "answer_length_hint": "", "options": [],
            }]
            with self.assertRaisesRegex(DocumentError, "position_info"):
                validate(item)


class DatabaseTests(unittest.TestCase):
    def setUp(self):
        directory = self.enterContext(tempfile.TemporaryDirectory())
        self.path = Path(directory) / "test db.sqlite"
        self.item, = read_inputs([EXAMPLE])
        self.item_id = self.item["meta"]["item_id"]
        storage.initialize(self.path)

    def test_round_trip_and_edit(self):
        item = self.item
        question = item["question"]
        analysis = item["analysis"]
        question["sentence_list"].append({"s_id": 1, "text": "We walk.", "jp_translation": ""})
        question["choice_items"][0]["correct_labels"] = ["B", "A"]
        question["blank_items"] = [{
            "blank_id": "①", "sentence_id": 3, "position_info": {"char_start": None, "char_end": 10},
            "expected_answer": "made", "answer_length_hint": "1語",
            "options": [{"label": "z", "text": "made"}, {"label": "a", "text": "make"}],
        }]
        question["error_items"] = [{
            "error_id": 27, "sentence_id": 1, "error_span_text": "walk",
            "correct_span_text": "walked", "is_multiple_errors": False,
        }]
        analysis["sentence_analysis"][0]["text"] = "Different analysis text."
        point = copy.deepcopy(analysis["grammar_points"][0])
        point["gp_id"] = 8
        point["rg_tags"] = ["RG1-1c"]
        point["related_grammar_points"] = [11]
        analysis["grammar_points"].append(point)
        self.assertEqual(storage.import_items(self.path, [item]), 1)
        self.assertEqual(storage.read_item(self.path, self.item_id), item)
        self.assertEqual(storage.search(self.path, keyword="WALK", rg_tags=["RG1-1c"])[0]["item_id"], self.item_id)
        with storage.connect(self.path) as conn:
            parent_id, = conn.execute("SELECT id FROM grammar_items").fetchone()
            blank_sid, = conn.execute("""
                SELECT grammar_sentences.s_id FROM grammar_blank_items
                JOIN grammar_sentences ON grammar_sentences.id = grammar_blank_items.sentence_id
            """).fetchone()
            self.assertEqual(blank_sid, 3)

        changed = copy.deepcopy(item)
        changed["meta"]["tags"] = ["更新済み"]
        changed["question"]["blank_items"] = []
        changed["analysis"]["grammar_points"] = []
        storage.replace_item(self.path, self.item_id, changed, expected=item)
        self.assertEqual(storage.read_item(self.path, self.item_id), changed)
        with storage.connect(self.path) as conn:
            self.assertEqual(conn.execute("SELECT id FROM grammar_items").fetchone()[0], parent_id)
            self.assertEqual(conn.execute("SELECT count(*) FROM grammar_blank_options").fetchone()[0], 0)
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
        with self.assertRaisesRegex(storage.StorageError, "別の操作"):
            storage.replace_item(self.path, self.item_id, item, expected=item)

    def test_batch_rollback_and_delete(self):
        storage.import_items(self.path, [self.item])
        second = copy.deepcopy(self.item)
        second["meta"]["item_id"] = "DEMO_UNIQUE"
        with self.assertRaisesRegex(storage.StorageError, "登録済み"):
            storage.import_items(self.path, [second, self.item])
        self.assertEqual([row["item_id"] for row in storage.search(self.path)], [self.item_id])
        with self.assertRaisesRegex(storage.StorageError, "見つかりません"):
            storage.delete_items(self.path, [self.item_id, "DEMO_MISSING"])
        self.assertEqual(storage.read_item(self.path, self.item_id), self.item)
        storage.delete_items(self.path, [self.item_id])
        self.assertEqual(storage.search(self.path), [])
        with storage.connect(self.path) as conn:
            self.assertEqual(conn.execute("PRAGMA foreign_key_check").fetchall(), [])
            self.assertEqual(conn.execute("SELECT count(*) FROM grammar_choice_options").fetchone()[0], 0)

    def test_legacy_read_and_upgrade(self):
        with sqlite3.connect(self.path) as conn:
            conn.execute("INSERT INTO grammar_items (item_id, problem_type) VALUES ('legacy', 'multiple_choice')")
            conn.execute("INSERT INTO grammar_sentences (id, item_id, s_id, text) VALUES (20, 'legacy', 5, 'I walk.')")
            conn.execute("INSERT INTO grammar_choice_questions (id, item_id) VALUES (30, 'legacy')")
            conn.execute("INSERT INTO grammar_choice_options (choice_id, label, text, is_correct) VALUES (30,'B','walk',1)")
            conn.execute("INSERT INTO grammar_points (item_id, gp_index, sentence_id) VALUES ('legacy', 5, 20)")
            conn.execute("INSERT INTO grammar_sentence_analysis (item_id, sentence_id) VALUES ('legacy', 20)")
            conn.execute("INSERT INTO grammar_wrong_choice_reasons (item_id, choice_label, reason_jp) VALUES ('legacy','A','理由')")
        old = storage.read_item(self.path, "legacy")
        self.assertEqual(old["analysis"]["grammar_points"][0]["gp_id"], 5)
        self.assertEqual(old["analysis"]["sentence_analysis"][0]["text"], "I walk.")
        self.assertEqual(old["analysis"]["answer_analysis"]["why_other_choices_wrong_jp"], ["A：理由"])
        before = self.path.read_bytes()
        validate(old)
        self.assertEqual(self.path.read_bytes(), before)
        storage.import_items(self.path, [self.item])
        self.assertEqual(storage.read_item(self.path, "legacy"), old)

    def test_streamlit_import_search_edit(self):
        with patch.dict(os.environ, {"GRAMMAR_DB_PATH": str(self.path)}):
            app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
            self.assertFalse(app.exception)
            app.radio[0].set_value("JSON取込").run()
            app.text_area[0].set_value(EXAMPLE.read_text(encoding="utf-8"))
            next(button for button in app.button if button.label == "新規登録").click().run()
            self.assertFalse(app.exception)
            self.assertTrue(app.success)
            app.radio[0].set_value("検索・閲覧").run()
            self.assertFalse(app.exception)
            self.assertTrue(app.dataframe)
            app.radio[0].set_value("JSON編集").run()
            edited = json.loads(app.text_area[0].value)
            edited["question"]["sentence_list"][0]["jp_translation"] = "新版の和訳"
            app.text_area[0].set_value(format_json(edited))
            next(button for button in app.button if button.label == "更新を保存").click().run()
            self.assertFalse(app.exception)
            self.assertEqual(storage.read_item(self.path, self.item_id), edited)
            app.radio[0].set_value("検索・閲覧").run()
            app.radio[0].set_value("JSON編集").run()
            self.assertEqual(json.loads(app.text_area[0].value), edited)


if __name__ == "__main__":
    unittest.main()
