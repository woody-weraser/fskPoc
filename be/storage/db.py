"""SQLite 스키마/연결. POC용 단순 구성."""
import sqlite3

SCHEMA = """
CREATE TABLE IF NOT EXISTS emails (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    message_id TEXT UNIQUE,
    source TEXT,
    from_addr TEXT,
    to_addr TEXT,
    subject TEXT,
    sent_at TEXT,
    received_at TEXT,
    body_text TEXT,
    email_type TEXT,
    email_type_code TEXT,
    email_type_reason TEXT,
    status TEXT,
    classifier_model TEXT,
    total_input_tokens INTEGER DEFAULT 0,
    total_output_tokens INTEGER DEFAULT 0,
    est_cost_usd REAL DEFAULT 0,
    created_at TEXT
);

CREATE TABLE IF NOT EXISTS attachments (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email_id INTEGER,
    filename TEXT,
    content_type TEXT,
    file_type TEXT,
    size_bytes INTEGER,
    doc_type TEXT,
    ocr_engine TEXT,
    status TEXT,
    error TEXT,
    data BLOB,
    ocr_pages_json TEXT,
    ocr_boxes_json TEXT,
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    est_cost_usd REAL DEFAULT 0,
    created_at TEXT,
    FOREIGN KEY(email_id) REFERENCES emails(id)
);

CREATE TABLE IF NOT EXISTS results (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    email_id INTEGER,
    attachment_id INTEGER,
    schema_kind TEXT,
    doc_type_or_email_type TEXT,
    extracted_json TEXT,
    confidence_json TEXT,
    model_name TEXT,
    input_tokens INTEGER DEFAULT 0,
    output_tokens INTEGER DEFAULT 0,
    est_cost_usd REAL DEFAULT 0,
    created_at TEXT,
    FOREIGN KEY(email_id) REFERENCES emails(id),
    FOREIGN KEY(attachment_id) REFERENCES attachments(id)
);
"""


def get_conn(db_path):
    conn = sqlite3.connect(db_path, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path):
    conn = get_conn(db_path)
    try:
        conn.executescript(SCHEMA)
        conn.commit()
    finally:
        conn.close()
