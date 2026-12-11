"""Streamlit interface for the entrance-grammar analysis system."""

import sqlite3
from pathlib import Path

import streamlit as st

from grammar_system import storage
from grammar_system.contract import DocumentError, format_json, parse_documents, validate

PAGES = ("検索・閲覧", "JSON取込", "JSON編集")
FILTER_LABELS = {
    "year": "年度", "level_tag": "レベル", "problem_type": "問題形式",
    "grammar_main_topic": "文法トピック", "source_exam": "出典",
}
UI_ERRORS = (ValueError, OSError, sqlite3.Error, OverflowError)


def write_fields(fields):
    for label, value in fields:
        if value:
            st.markdown(f"**{label}**")
            st.text(value)


def show_question(question):
    write_fields((
        ("日本語の指示", question["instructions_jp"]), ("英語の指示", question["instructions_en"]),
        ("前の文脈", question["context_before"]),
    ))
    for sentence in question["sentence_list"]:
        st.text(sentence["text"])
        if sentence["jp_translation"]:
            st.text(sentence["jp_translation"])
    if question["context_after"]:
        st.text(question["context_after"])
    for choice in question["choice_items"]:
        if choice["question_text"]:
            st.text(choice["question_text"])
        for option in choice["options"]:
            st.text(f'{option["label"]}  {option["text"]}')
        if choice["correct_labels"]:
            st.text("正答 " + "、".join(choice["correct_labels"]))
    for blank in question["blank_items"]:
        st.text(f'空所 {blank["blank_id"]}  {blank["expected_answer"]}')
        if blank["answer_length_hint"]:
            st.text(blank["answer_length_hint"])
        for option in blank["options"]:
            st.text(f'{option["label"]}  {option["text"]}')
    for error in question["error_items"]:
        st.text(f'{error["error_span_text"]} → {error["correct_span_text"]}')


def show_item(item):
    meta, question, analysis = (item[key] for key in ("meta", "question", "analysis"))
    st.subheader(" · ".join(filter(None, (meta["source_exam"], meta["question_number"]))) or meta["item_id"])
    st.caption(" · ".join(filter(None, (
        meta["item_id"], meta["year"], meta["level_tag"], meta["grammar_main_topic"], question["problem_type"],
    ))))
    st.subheader("設問")
    show_question(question)

    answer = analysis["answer_analysis"]
    model = question["model_answer"]
    st.subheader("解答と解説")
    write_fields((
        ("解答例", model["answer_en"]), ("和訳", model["answer_jp"]),
        ("正答の要点", answer["correct_answer_summary_jp"]),
        ("英語での解説", answer["correct_answer_summary_en"]), ("難易度の理由", answer["difficulty_reason_jp"]),
    ))
    for reason in answer["why_other_choices_wrong_jp"]:
        st.text(reason)

    if analysis["grammar_points"]:
        st.subheader("文法ポイント")
        for point in analysis["grammar_points"]:
            st.text(" / ".join(filter(None, (point["label_jp"], point["label_en"]))))
            st.caption(" · ".join(filter(None, (point["focus_expression"]["text"], *point["rg_tags"]))))
            st.text(point["explanation_jp"])
            if point["explanation_en"]:
                st.text(point["explanation_en"])
            for error in point["typical_errors"]:
                st.text(error)
    if analysis["sentence_analysis"]:
        st.subheader("文構造")
        for entry in analysis["sentence_analysis"]:
            st.text(entry["text"])
            st.text(entry["clause_structure"])
            if entry["notes_jp"]:
                st.text(entry["notes_jp"])
    teaching = analysis["teaching_notes"]
    write_fields((
        ("指導の焦点", teaching["instructional_focus_jp"]), ("解き方", teaching["recommended_step_jp"]),
        ("確認質問", "\n".join(teaching["follow_up_questions_jp"])), ("出典・解答に関するメモ", meta["note_for_db"]),
    ))
    try:
        validate(item)
    except DocumentError as error:
        st.warning(f"既存データの形式検証結果　{error}")
    with st.expander("統一JSON"):
        st.json(item, expanded=False)
    st.download_button("JSONをダウンロード", format_json(item) + "\n", "grammar-item.json", "application/json")


def search_items(path, *, key):
    values = storage.filter_values(path)
    with st.sidebar:
        keyword = st.text_input("キーワード", key=f"{key}-keyword")
        filters = {
            name: st.selectbox(label, [None, *values[name]], format_func=lambda value: value or "すべて",
                               key=f"{key}-{name}")
            for name, label in FILTER_LABELS.items()
        }
        tags = st.multiselect("RGタグ", values["rg_tags"], key=f"{key}-tags")
        limit = st.number_input("表示件数の上限", 10, 200, 50, 10, key=f"{key}-limit")
    return storage.search(path, keyword=keyword, rg_tags=tags, limit=limit, **filters)


def select_item(path, *, editing):
    key = "edit" if editing else "view"
    rows = search_items(path, key=key)
    if not rows:
        st.info("検索条件に合う問題がありません。")
        return
    if not editing:
        st.dataframe(rows, hide_index=True)
    by_id = {row["item_id"]: row for row in rows}

    def label(item_id):
        row = by_id[item_id]
        return " · ".join(filter(None, (row["source_exam"], row["question_number"], item_id)))

    item_id = st.selectbox("問題を選択", list(by_id), format_func=label, key=f"{key}-item")
    item = storage.read_item(path, item_id)
    if editing:
        edit_item(path, item_id, item)
    else:
        show_item(item)


def edit_item(path, item_id, document):
    state_key = (str(path), item_id)
    state = st.session_state.get("edit_source")
    reset = st.button("DBから再読込")
    if reset or not state or state["key"] != state_key or "editing_json" not in st.session_state:
        st.session_state["edit_source"] = {"key": state_key, "document": document}
        st.session_state["editing_json"] = format_json(document)
    if message := st.session_state.pop("edit_notice", None):
        st.success(message)

    with st.form("edit"):
        text = st.text_area("統一JSON本文", height=440, key="editing_json")
        check, save = st.columns(2)
        check_clicked = check.form_submit_button("検証")
        save_clicked = save.form_submit_button("更新を保存", type="primary")
    if check_clicked or save_clicked:
        try:
            replacement, = parse_documents(text, json_only=True)
            if replacement["meta"]["item_id"] != item_id:
                raise DocumentError("編集対象の問題IDは変更できません。")
            if check_clicked:
                st.success("形式と文IDの参照を検証しました。")
            else:
                storage.replace_item(
                    path, item_id, replacement, expected=st.session_state["edit_source"]["document"],
                )
                st.session_state["edit_source"]["document"] = replacement
                st.session_state["edit_notice"] = "更新を保存しました。"
                st.rerun()
        except UI_ERRORS as error:
            st.error(str(error))


def import_items(path):
    st.subheader("プラグインの回答を取り込む")
    st.caption("統一JSON、または小問ごとの json コードブロックを含む回答を読み込めます。")
    files = st.file_uploader("ファイルを選択", type=["json", "md", "txt"], accept_multiple_files=True)
    pasted = st.text_area("回答を貼り付け", height=220)
    check, store = st.columns(2)
    validate_clicked = check.button("入力を検証")
    import_clicked = store.button("新規登録", type="primary")
    if not (validate_clicked or import_clicked):
        return
    try:
        documents = []
        for file in files:
            try:
                documents.extend(parse_documents(
                    file.getvalue().decode("utf-8"), json_only=Path(file.name).suffix.lower() == ".json",
                ))
            except (DocumentError, UnicodeError) as error:
                raise DocumentError(f"{file.name}: {error}") from error
        if pasted.strip():
            documents.extend(parse_documents(pasted))
        if not documents:
            raise DocumentError("ファイルを選ぶか回答を貼り付けてください。")
        if import_clicked:
            count = storage.import_items(path, documents)
            st.success(f"{count} 件を登録しました。")
        else:
            st.success(f"{len(documents)} 件の形式と文IDの参照を検証しました。")
        st.dataframe([item["meta"] for item in documents], hide_index=True)
    except UI_ERRORS as error:
        st.error(str(error))


def main(default_page=0):
    st.set_page_config(page_title="入試英文法解析システム", layout="wide")
    st.title("入試英文法解析システム")
    with st.sidebar:
        configured = st.text_input("SQLite DB のパス", str(storage.db_path()))
    path = storage.db_path(configured)
    try:
        if not path.exists():
            st.info("DBを初期化してから、統一JSONを取り込んでください。")
            if st.button("このパスに空のDBを作成", type="primary"):
                storage.initialize(path)
                st.rerun()
            return

        page = st.radio("操作", PAGES, index=default_page, horizontal=True, label_visibility="collapsed")
        if page == "JSON取込":
            import_items(path)
        else:
            select_item(path, editing=page == "JSON編集")
    except UI_ERRORS as error:
        st.error(str(error))


if __name__ == "__main__":
    main()
