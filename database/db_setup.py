"""Schema creation and automatic seeding of the knowledge base into SQLite."""
import json

from knowledge_base.categories import CATEGORIES, CASE_TYPES, QUESTIONS
from knowledge_base.departments import DEPARTMENTS
from knowledge_base.rules import RULES
from .db_connection import get_connection

SCHEMA = """
CREATE TABLE IF NOT EXISTS students (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    student_number TEXT UNIQUE,
    full_name TEXT NOT NULL,
    email TEXT NOT NULL,
    faculty TEXT,
    academic_level TEXT
);
CREATE TABLE IF NOT EXISTS departments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    code TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL UNIQUE,
    email TEXT NOT NULL,
    description TEXT
);
CREATE TABLE IF NOT EXISTS categories (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_type TEXT NOT NULL,
    category_code TEXT NOT NULL,
    subcategory_code TEXT,
    label TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS questions (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    question_key TEXT NOT NULL UNIQUE,
    text TEXT NOT NULL,
    options TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS rules (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    rule_id TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL,
    conditions TEXT NOT NULL,
    conclusions TEXT NOT NULL,
    explanation TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS cases (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_number TEXT NOT NULL UNIQUE,
    submission_key TEXT,
    student_id INTEGER NOT NULL REFERENCES students(id),
    case_type TEXT NOT NULL,
    category_code TEXT NOT NULL,
    subcategory_code TEXT,
    description TEXT NOT NULL,
    priority TEXT NOT NULL CHECK (priority IN ('Low','Medium','High')),
    status TEXT NOT NULL DEFAULT 'Submitted',
    created_at TEXT NOT NULL DEFAULT (datetime('now'))
);
CREATE TABLE IF NOT EXISTS case_answers (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    question_key TEXT NOT NULL REFERENCES questions(question_key),
    answer TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS case_results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    result_type TEXT NOT NULL CHECK (result_type IN ('department','action','rule','missing_info')),
    value TEXT NOT NULL,
    department_id INTEGER REFERENCES departments(id),
    rule_id TEXT REFERENCES rules(rule_id),
    explanation TEXT
);
CREATE TABLE IF NOT EXISTS email_logs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    case_id INTEGER NOT NULL REFERENCES cases(id) ON DELETE CASCADE,
    department_id INTEGER REFERENCES departments(id),
    recipient TEXT NOT NULL,
    subject TEXT NOT NULL,
    body TEXT NOT NULL,
    html_body TEXT NOT NULL DEFAULT '',
    kind TEXT NOT NULL DEFAULT 'department',
    status TEXT NOT NULL DEFAULT 'generated (not sent)',
    created_at TEXT NOT NULL DEFAULT (datetime('now')),
    updated_at TEXT,
    sent_at TEXT,
    error TEXT
);
CREATE TABLE IF NOT EXISTS app_settings (
    setting_key TEXT PRIMARY KEY,
    setting_value TEXT NOT NULL
);
"""


def seed_knowledge_base(conn):
    """Idempotent upserts so the DB mirrors the Python knowledge base.
    Department e-mails are only set on first insert so admin edits are kept."""
    for d in DEPARTMENTS:
        conn.execute("""INSERT INTO departments(code,name,email,description) VALUES(?,?,?,?)
                        ON CONFLICT(code) DO UPDATE SET name=excluded.name,
                        description=excluded.description""", (d["code"], d["name"], d["email"], d["description"]))
    for key, q in QUESTIONS.items():
        conn.execute("""INSERT INTO questions(question_key,text,options) VALUES(?,?,?)
                        ON CONFLICT(question_key) DO UPDATE SET text=excluded.text,options=excluded.options""",
                     (key, q["text"], json.dumps(q["options"])))
    for r in RULES:
        conn.execute("""INSERT INTO rules(rule_id,name,conditions,conclusions,explanation) VALUES(?,?,?,?,?)
                        ON CONFLICT(rule_id) DO UPDATE SET name=excluded.name,conditions=excluded.conditions,
                        conclusions=excluded.conclusions,explanation=excluded.explanation""",
                     (r.id, r.name, json.dumps(r.conditions), json.dumps(r.conclusions), r.explanation))
    for ctype, cats in CATEGORIES.items():
        for ccode, cat in cats.items():
            rows = [(ctype, ccode, None, cat["label"])] + \
                   [(ctype, ccode, sc, lbl) for sc, lbl in cat["subcategories"].items()]
            for row in rows:
                exists = conn.execute("SELECT id FROM categories WHERE case_type=? AND category_code=? "
                                      "AND COALESCE(subcategory_code,'')=COALESCE(?, '')", row[:3]).fetchone()
                if exists:
                    conn.execute("UPDATE categories SET label=? WHERE id=?", (row[3], exists["id"]))
                else:
                    conn.execute("INSERT INTO categories(case_type,category_code,subcategory_code,label) VALUES(?,?,?,?)", row)
    conn.commit()


def initialize_database(db_path=None):
    """Create tables and seed the knowledge base; safe to call on every start."""
    conn = get_connection(db_path)
    try:
        conn.executescript(SCHEMA)
        case_columns = {row["name"] for row in conn.execute("PRAGMA table_info(cases)")}
        if "submission_key" not in case_columns:
            conn.execute("ALTER TABLE cases ADD COLUMN submission_key TEXT")
        email_columns = {row["name"] for row in conn.execute("PRAGMA table_info(email_logs)")}
        if "html_body" not in email_columns:
            conn.execute("ALTER TABLE email_logs ADD COLUMN html_body TEXT NOT NULL DEFAULT ''")
        if "kind" not in email_columns:
            conn.execute("ALTER TABLE email_logs ADD COLUMN kind TEXT NOT NULL DEFAULT 'department'")
        if "updated_at" not in email_columns:
            conn.execute("ALTER TABLE email_logs ADD COLUMN updated_at TEXT")
        if "sent_at" not in email_columns:
            conn.execute("ALTER TABLE email_logs ADD COLUMN sent_at TEXT")
        if "error" not in email_columns:
            conn.execute("ALTER TABLE email_logs ADD COLUMN error TEXT")
        conn.execute("""UPDATE email_logs SET sent_at=COALESCE(sent_at,created_at),
                        updated_at=COALESCE(updated_at,created_at)
                        WHERE status IN ('sent','test_redirected')""")
        conn.execute("CREATE UNIQUE INDEX IF NOT EXISTS idx_cases_submission_key "
                     "ON cases(submission_key) WHERE submission_key IS NOT NULL")
        seed_knowledge_base(conn)
    finally:
        conn.close()
    return db_path
