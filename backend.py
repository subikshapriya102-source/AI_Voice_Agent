import os
import re
import json
import sqlite3
import threading
import uuid
from datetime import datetime
from typing import Optional

from dotenv import load_dotenv
from google import genai

load_dotenv()

DB_NAME = os.getenv("DB_NAME", "chat_history.db")
GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
GEMINI_MODEL = os.getenv("GEMINI_MODEL", "gemini-2.5-flash")
DB_LOCK = threading.RLock()


def now_text():
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def get_connection():
    conn = sqlite3.connect(DB_NAME, timeout=30, check_same_thread=False)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys=ON")
    return conn


def init_db():
    with DB_LOCK:
        conn = get_connection()
        conn.executescript("""
        CREATE TABLE IF NOT EXISTS customers (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            name TEXT, dob TEXT, requirement TEXT, budget TEXT,
            interest TEXT, callback_time TEXT,
            preferred_language TEXT DEFAULT 'English',
            qualification TEXT DEFAULT 'Pending',
            created_at TEXT, updated_at TEXT
        );
        CREATE TABLE IF NOT EXISTS chats (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            customer_id INTEGER, role TEXT, message TEXT, created_at TEXT
        );
        CREATE TABLE IF NOT EXISTS interactions (
            id TEXT PRIMARY KEY, customer_id INTEGER, status TEXT,
            started_at TEXT, ended_at TEXT, duration INTEGER,
            summary TEXT, failure_reason TEXT, qualification TEXT
        );
        CREATE INDEX IF NOT EXISTS idx_chats_customer ON chats(customer_id, id);
        CREATE INDEX IF NOT EXISTS idx_interactions_customer ON interactions(customer_id);
        """)
        # Add missing columns safely for databases created by earlier versions.
        migrations = {
            "customers": {
                "name":"TEXT", "dob":"TEXT", "requirement":"TEXT", "budget":"TEXT",
                "interest":"TEXT", "callback_time":"TEXT",
                "preferred_language":"TEXT DEFAULT 'English'",
                "qualification":"TEXT DEFAULT 'Pending'",
                "created_at":"TEXT", "updated_at":"TEXT"
            },
            "chats": {"customer_id":"INTEGER", "role":"TEXT", "message":"TEXT", "created_at":"TEXT"},
            "interactions": {
                "customer_id":"INTEGER", "status":"TEXT", "started_at":"TEXT",
                "ended_at":"TEXT", "duration":"INTEGER", "summary":"TEXT",
                "failure_reason":"TEXT", "qualification":"TEXT"
            }
        }
        for table, cols in migrations.items():
            existing = {r["name"] for r in conn.execute(f"PRAGMA table_info({table})")}
            for col, definition in cols.items():
                if col not in existing:
                    conn.execute(f"ALTER TABLE {table} ADD COLUMN {col} {definition}")
        conn.commit()
        conn.close()


def get_customer(customer_id):
    conn = get_connection()
    row = conn.execute("SELECT * FROM customers WHERE id=?", (customer_id,)).fetchone()
    conn.close()
    return dict(row) if row else None


def get_customers():
    conn = get_connection()
    rows = conn.execute("SELECT * FROM customers ORDER BY id DESC").fetchall()
    conn.close()
    return [dict(r) for r in rows]


def save_customer(customer_id=None, details=None):
    details = details or {}
    allowed = ("name", "dob", "requirement", "budget", "interest",
               "callback_time", "preferred_language", "qualification")
    clean = {}
    for key in allowed:
        value = details.get(key)
        if value is not None and str(value).strip():
            clean[key] = str(value).strip()

    conn = get_connection()
    if customer_id is not None:
        old = conn.execute("SELECT * FROM customers WHERE id=?", (customer_id,)).fetchone()
        if not old:
            conn.close()
            raise ValueError("Customer record not found.")
        merged = dict(old)
        merged.update(clean)
        conn.execute("""
            UPDATE customers SET name=?, dob=?, requirement=?, budget=?, interest=?,
            callback_time=?, preferred_language=?, qualification=?, updated_at=?
            WHERE id=?
        """, (merged.get("name"), merged.get("dob"), merged.get("requirement"),
              merged.get("budget"), merged.get("interest"), merged.get("callback_time"),
              merged.get("preferred_language") or "English",
              merged.get("qualification") or "Pending", now_text(), customer_id))
        conn.commit()
        conn.close()
        return customer_id

    cur = conn.execute("""
        INSERT INTO customers(name,dob,requirement,budget,interest,callback_time,
        preferred_language,qualification,created_at,updated_at)
        VALUES(?,?,?,?,?,?,?,?,?,?)
    """, (clean.get("name"), clean.get("dob"), clean.get("requirement"),
          clean.get("budget"), clean.get("interest"), clean.get("callback_time"),
          clean.get("preferred_language") or "English",
          clean.get("qualification") or "Pending", now_text(), now_text()))
    new_id = cur.lastrowid
    conn.commit()
    conn.close()
    return new_id


def add_chat(customer_id, role, message):
    conn = get_connection()
    conn.execute("INSERT INTO chats(customer_id,role,message,created_at) VALUES(?,?,?,?)",
                 (customer_id, role, message, now_text()))
    conn.commit()
    conn.close()


def get_chat_history(customer_id, limit=100):
    conn = get_connection()
    rows = conn.execute("""
        SELECT role,message,created_at FROM
        (SELECT id,role,message,created_at FROM chats WHERE customer_id=? ORDER BY id DESC LIMIT ?)
        ORDER BY id ASC
    """, (customer_id, limit)).fetchall()
    conn.close()
    return [dict(r) for r in rows]


def qualify_lead(customer):
    fields = ("requirement", "budget", "interest")
    if all(str(customer.get(k) or "").strip() for k in fields):
        return "Qualified"
    if any(str(customer.get(k) or "").strip() for k in fields):
        return "In Progress"
    return "Pending"


def start_interaction(customer_id):
    iid = str(uuid.uuid4())
    conn = get_connection()
    conn.execute("""INSERT INTO interactions(id,customer_id,status,started_at,qualification)
                    VALUES(?,?,'In Progress',?,'Pending')""", (iid, customer_id, now_text()))
    conn.commit()
    conn.close()
    return iid


def finish_interaction(interaction_id, customer_id, summary="", status="Completed", failure_reason=None):
    customer = get_customer(customer_id) or {}
    conn = get_connection()
    row = conn.execute("SELECT started_at FROM interactions WHERE id=?", (interaction_id,)).fetchone()
    duration = 0
    if row and row["started_at"]:
        try:
            start = datetime.strptime(row["started_at"], "%Y-%m-%d %H:%M:%S")
            duration = max(0, int((datetime.now() - start).total_seconds()))
        except ValueError:
            pass
    conn.execute("""UPDATE interactions SET status=?,ended_at=?,duration=?,summary=?,
                    failure_reason=?,qualification=? WHERE id=?""",
                 (status, now_text(), duration, summary, failure_reason,
                  customer.get("qualification") or "Pending", interaction_id))
    conn.commit()
    conn.close()


def _gemini_client():
    if not GEMINI_API_KEY:
        raise RuntimeError("GEMINI_API_KEY .env file-la set pannala. API key-ai chat-la share pannadheenga.")
    return genai.Client(api_key=GEMINI_API_KEY)


def _parse_json(raw):
    raw = (raw or "").strip()
    raw = re.sub(r"^```(?:json)?\s*", "", raw, flags=re.I)
    raw = re.sub(r"\s*```$", "", raw)
    start, end = raw.find("{"), raw.rfind("}")
    if start < 0 or end < start:
        raise ValueError("AI response JSON format-la varala. Please try again.")
    return json.loads(raw[start:end+1])


def generate_ai_response(customer_id, user_message, selected_language="Auto"):
    customer = get_customer(customer_id) or {}
    history = get_chat_history(customer_id, 15)
    conversation = "\n".join(f'{x["role"]}: {x["message"]}' for x in history
                            if x["role"] in ("user", "assistant"))
    lang = ("Reply in Tamil." if selected_language == "Tamil" else
            "Reply in English." if selected_language == "English" else
            "Reply in the same language as the customer. Support Tamil and English.")
    prompt = f"""
You are Alex, a polite customer support and lead qualification assistant.
{lang}
Existing customer details (do not erase unless corrected):
{json.dumps(customer, ensure_ascii=False)}
Recent conversation:
{conversation}
Latest customer message:
{user_message}

Understand Tamil and English. Ask only one useful question at a time.
Extract only facts clearly stated. Never guess or invent details.
If customer corrects a detail, return the corrected value.
Date of birth is optional; do not ask unless relevant or volunteered.
For fields not newly stated/corrected, return null.
Return ONLY valid JSON in this exact shape:
{{
 "reply":"short natural answer",
 "summary":"one sentence summary",
 "customer":{{
  "name":null,"dob":null,"requirement":null,"budget":null,
  "interest":null,"callback_time":null,"preferred_language":null
 }}
}}
"""
    response = _gemini_client().models.generate_content(model=GEMINI_MODEL, contents=prompt)
    return _parse_json(response.text)


def process_customer_message(customer_id, message, selected_language="Auto"):
    add_chat(customer_id, "user", message)
    result = generate_ai_response(customer_id, message, selected_language)
    reply = str(result.get("reply") or "Could you please explain your requirement?")
    details = result.get("customer") or {}
    if isinstance(details, dict):
        save_customer(customer_id, details)
    customer = get_customer(customer_id) or {}
    save_customer(customer_id, {"qualification": qualify_lead(customer)})
    add_chat(customer_id, "assistant", reply)
    return reply, str(result.get("summary") or "Conversation completed.")


init_db()
