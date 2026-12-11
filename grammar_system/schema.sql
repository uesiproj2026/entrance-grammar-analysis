CREATE TABLE IF NOT EXISTS grammar_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT UNIQUE NOT NULL,
    source_exam TEXT,
    year TEXT,
    question_number TEXT,
    level_tag TEXT,
    difficulty TEXT,
    grammar_main_topic TEXT,
    cefr_level TEXT,
    note_for_db TEXT,

    problem_type TEXT,
    instructions_jp TEXT,
    instructions_en TEXT,
    context_before TEXT,
    context_after TEXT,

    model_answer_en TEXT,
    model_answer_jp TEXT,

    answer_correct_summary_jp TEXT,
    answer_correct_summary_en TEXT,
    answer_difficulty_reason_jp TEXT,

    teaching_instructional_focus_jp TEXT,
    teaching_recommended_step_jp TEXT
);

CREATE TABLE IF NOT EXISTS grammar_item_tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL,
    tag TEXT NOT NULL,
    FOREIGN KEY (item_id) REFERENCES grammar_items(item_id)
);

CREATE TABLE IF NOT EXISTS grammar_item_subtopics (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL,
    sub_topic TEXT NOT NULL,
    FOREIGN KEY (item_id) REFERENCES grammar_items(item_id)
);

CREATE TABLE IF NOT EXISTS grammar_sentences (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL,
    s_id INTEGER NOT NULL,
    text TEXT NOT NULL,
    jp_translation TEXT,
    UNIQUE (item_id, s_id),
    FOREIGN KEY (item_id) REFERENCES grammar_items(item_id)
);

CREATE TABLE IF NOT EXISTS grammar_blank_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL,
    blank_label TEXT,
    sentence_id INTEGER,
    char_start INTEGER,
    char_end INTEGER,
    expected_answer TEXT,
    answer_length_hint TEXT,
    FOREIGN KEY (item_id) REFERENCES grammar_items(item_id),
    FOREIGN KEY (sentence_id) REFERENCES grammar_sentences(id)
);

CREATE TABLE IF NOT EXISTS grammar_blank_options (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    blank_id INTEGER NOT NULL,
    label TEXT,
    text TEXT NOT NULL,
    FOREIGN KEY (blank_id) REFERENCES grammar_blank_items(id)
);

CREATE TABLE IF NOT EXISTS grammar_choice_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL,
    question_text TEXT,
    FOREIGN KEY (item_id) REFERENCES grammar_items(item_id)
);

CREATE TABLE IF NOT EXISTS grammar_choice_options (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    choice_id INTEGER NOT NULL,
    label TEXT,
    text TEXT NOT NULL,
    is_correct INTEGER NOT NULL DEFAULT 0,
    FOREIGN KEY (choice_id) REFERENCES grammar_choice_questions(id)
);

CREATE TABLE IF NOT EXISTS grammar_error_items (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL,
    sentence_id INTEGER,
    error_span_text TEXT,
    correct_span_text TEXT,
    is_multiple_errors INTEGER DEFAULT 0,
    FOREIGN KEY (item_id) REFERENCES grammar_items(item_id),
    FOREIGN KEY (sentence_id) REFERENCES grammar_sentences(id)
);

CREATE TABLE IF NOT EXISTS grammar_points (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL,
    gp_index INTEGER,
    label_jp TEXT,
    label_en TEXT,
    sentence_id INTEGER,
    focus_text TEXT,
    token_start INTEGER,
    token_end INTEGER,
    explanation_jp TEXT,
    explanation_en TEXT,
    typical_errors_json TEXT,
    related_points_json TEXT,
    FOREIGN KEY (item_id) REFERENCES grammar_items(item_id),
    FOREIGN KEY (sentence_id) REFERENCES grammar_sentences(id)
);

CREATE TABLE IF NOT EXISTS grammar_gp_rg_tags (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    gp_id INTEGER NOT NULL,
    rg_tag TEXT NOT NULL,
    FOREIGN KEY (gp_id) REFERENCES grammar_points(id)
);

CREATE TABLE IF NOT EXISTS grammar_sentence_analysis (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL,
    sentence_id INTEGER NOT NULL,
    clause_structure TEXT,
    rg_sentence_tags_json TEXT,
    notes_jp TEXT,
    FOREIGN KEY (item_id) REFERENCES grammar_items(item_id),
    FOREIGN KEY (sentence_id) REFERENCES grammar_sentences(id)
);

CREATE TABLE IF NOT EXISTS grammar_wrong_choice_reasons (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL,
    choice_label TEXT,
    reason_jp TEXT,
    FOREIGN KEY (item_id) REFERENCES grammar_items(item_id)
);

CREATE TABLE IF NOT EXISTS grammar_followup_questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    item_id TEXT NOT NULL,
    question_text_jp TEXT,
    FOREIGN KEY (item_id) REFERENCES grammar_items(item_id)
);
