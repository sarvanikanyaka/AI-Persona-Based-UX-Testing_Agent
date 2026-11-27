"""The demo shop's own database (SQLite file: data/shop.db).

Stores every customer account, order and support message, whether a person
or a Fieldtest persona created it. Passwords are stored as salted hashes and
only the last 4 digits of a card are kept, never the full number or CVV.
"""
import hashlib
import hmac
import json
import os
import random
import secrets
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path

DB = Path(__file__).resolve().parent.parent / "data" / "shop.db"
DB.parent.mkdir(exist_ok=True)
_lock = threading.Lock()

SCHEMA = """
CREATE TABLE IF NOT EXISTS customers (
  id INTEGER PRIMARY KEY AUTOINCREMENT, version TEXT, name TEXT, email TEXT,
  password_hash TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS orders (
  id INTEGER PRIMARY KEY AUTOINCREMENT, order_no TEXT, version TEXT, name TEXT, address TEXT,
  pin TEXT, phone TEXT, items TEXT, item_total INTEGER, shipping INTEGER, fees INTEGER,
  total INTEGER, shipping_method TEXT, card_last4 TEXT, status TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS sessions (
  token TEXT PRIMARY KEY, customer_id INTEGER, version TEXT, method TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS otps (
  id INTEGER PRIMARY KEY AUTOINCREMENT, version TEXT, email TEXT, code TEXT, expires_at TEXT,
  attempts INTEGER DEFAULT 0, used INTEGER DEFAULT 0
);
CREATE TABLE IF NOT EXISTS emails (
  id INTEGER PRIMARY KEY AUTOINCREMENT, version TEXT, to_email TEXT, subject TEXT, body TEXT, created_at TEXT
);
CREATE TABLE IF NOT EXISTS messages (
  id INTEGER PRIMARY KEY AUTOINCREMENT, ticket_no TEXT, version TEXT, email TEXT, topic TEXT,
  message TEXT, created_at TEXT
);
"""


def _conn():
    c = sqlite3.connect(DB, check_same_thread=False)
    c.row_factory = sqlite3.Row
    return c


def init():
    with _lock, _conn() as c:
        c.executescript(SCHEMA)


def _now():
    return datetime.now().isoformat(timespec="seconds")


def _hash(password):
    salt = os.urandom(8).hex()
    return salt + "$" + hashlib.sha256((salt + password).encode()).hexdigest()


def add_customer(version, name, email, password):
    with _lock, _conn() as c:
        cur = c.execute("INSERT INTO customers (version, name, email, password_hash, created_at) VALUES (?,?,?,?,?)",
                        (version, name.strip(), email.strip().lower(), _hash(password), _now()))
        return cur.lastrowid


def _check(password, stored):
    try:
        salt, digest = stored.split("$", 1)
    except (ValueError, AttributeError):
        return False
    return hmac.compare_digest(hashlib.sha256((salt + password).encode()).hexdigest(), digest)


def find_customer(version, email):
    with _lock, _conn() as c:
        r = c.execute("SELECT * FROM customers WHERE version=? AND email=? ORDER BY id DESC LIMIT 1",
                      (version, email.strip().lower())).fetchone()
    return dict(r) if r else None


def login_password(version, email, password):
    cust = find_customer(version, email)
    return cust if cust and _check(password, cust["password_hash"]) else None


def start_session(version, customer_id, method):
    token = secrets.token_urlsafe(24)
    with _lock, _conn() as c:
        c.execute("INSERT INTO sessions (token, customer_id, version, method, created_at) VALUES (?,?,?,?,?)",
                  (token, customer_id, version, method, _now()))
    return token


def customer_for(token, version):
    if not token:
        return None
    with _lock, _conn() as c:
        r = c.execute("""SELECT c.id, c.name, c.email FROM sessions s JOIN customers c ON c.id = s.customer_id
                         WHERE s.token=? AND s.version=?""", (token, version)).fetchone()
    return dict(r) if r else None


def end_session(token):
    with _lock, _conn() as c:
        c.execute("DELETE FROM sessions WHERE token=?", (token,))


OTP_MINUTES = 10
OTP_ATTEMPTS = 5


def send_otp(version, email):
    """Create a 6-digit code and 'send' it. In this demo the email lands in the demo inbox
    (Fieldtest > Shop database > Inbox) instead of a real mailbox."""
    email = email.strip().lower()
    cust = find_customer(version, email)
    if not cust:
        return False
    code = f"{secrets.randbelow(1000000):06d}"
    expires = (datetime.now() + timedelta(minutes=OTP_MINUTES)).isoformat(timespec="seconds")
    with _lock, _conn() as c:
        c.execute("UPDATE otps SET used=1 WHERE version=? AND email=?", (version, email))
        c.execute("INSERT INTO otps (version, email, code, expires_at) VALUES (?,?,?,?)", (version, email, code, expires))
        c.execute("INSERT INTO emails (version, to_email, subject, body, created_at) VALUES (?,?,?,?,?)",
                  (version, email, f"Your Trinitra AI login code is {code}",
                   f"Hi {cust['name'].split(' ')[0]},\n\nYour one-time login code is {code}. "
                   f"It expires in {OTP_MINUTES} minutes. If you didn't ask for it, you can ignore this email.", _now()))
    return True


def verify_otp(version, email, code):
    """Returns (customer, error)."""
    email = email.strip().lower()
    with _lock, _conn() as c:
        r = c.execute("SELECT * FROM otps WHERE version=? AND email=? AND used=0 ORDER BY id DESC LIMIT 1",
                      (version, email)).fetchone()
        if not r:
            return None, "That code has expired. Ask for a new one."
        if r["attempts"] >= OTP_ATTEMPTS:
            c.execute("UPDATE otps SET used=1 WHERE id=?", (r["id"],))
            return None, "Too many wrong attempts. Ask for a new code."
        if datetime.fromisoformat(r["expires_at"]) < datetime.now():
            c.execute("UPDATE otps SET used=1 WHERE id=?", (r["id"],))
            return None, "That code has expired. Ask for a new one."
        if not hmac.compare_digest(r["code"], code.strip()):
            c.execute("UPDATE otps SET attempts = attempts + 1 WHERE id=?", (r["id"],))
            left = OTP_ATTEMPTS - r["attempts"] - 1
            return None, f"That code isn't right. {left} attempt{'s' if left != 1 else ''} left."
        c.execute("UPDATE otps SET used=1 WHERE id=?", (r["id"],))
    return find_customer(version, email), None


def add_order(version, co, items, shipping, fees, card_last4):
    order_no = "TR" + str(random.randint(100000, 999999))
    item_total = sum(p["price"] for p in items)
    with _lock, _conn() as c:
        c.execute("""INSERT INTO orders (order_no, version, name, address, pin, phone, items, item_total, shipping, fees,
                     total, shipping_method, card_last4, status, created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?,?,?,?,?)""",
                  (order_no, version, co.get("fullname", ""), co.get("addr", ""), co.get("pin", ""), co.get("phone", ""),
                   json.dumps([{"id": p["id"], "brand": p["brand"], "name": p["name"], "price": p["price"]} for p in items]),
                   item_total, shipping, fees, item_total + shipping + fees, co.get("ship", "standard"),
                   card_last4, "Confirmed", _now()))
    return order_no


def add_message(version, email, topic, message):
    ticket_no = "T" + str(random.randint(10000, 99999))
    with _lock, _conn() as c:
        c.execute("INSERT INTO messages (ticket_no, version, email, topic, message, created_at) VALUES (?,?,?,?,?,?)",
                  (ticket_no, version, email.strip().lower(), topic, message.strip(), _now()))
    return ticket_no


def all_rows(table):
    with _lock, _conn() as c:
        rows = [dict(r) for r in c.execute(f"SELECT * FROM {table} ORDER BY id DESC")]
    for r in rows:
        if "items" in r:
            r["items"] = json.loads(r["items"] or "[]")
        r.pop("password_hash", None)
    return rows


def clear():
    with _lock, _conn() as c:
        for t in ("customers", "orders", "messages", "sessions", "otps", "emails"):
            c.execute(f"DELETE FROM {t}")


init()
