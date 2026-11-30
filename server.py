"""TestAtlas same-origin web server and SQLite-backed API.

Run with: python server.py
Set ADMIN_EMAIL and ADMIN_PASSWORD before starting to bootstrap the admin user.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import mimetypes
import os
import re
import secrets
import sqlite3
import time
from http import HTTPStatus
from http.cookies import SimpleCookie
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlsplit


ROOT = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("TESTATLAS_DATA_DIR", ROOT / "data")).resolve()
DB_PATH = Path(os.environ.get("TESTATLAS_DB_PATH", DATA_DIR / "testatlas.sqlite3")).resolve()
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8000"))
SESSION_SECONDS = 60 * 60 * 24 * 14
MAX_BODY = 64 * 1024
EMAIL_RE = re.compile(r"^[^\s@]+@[^\s@]+\.[^\s@]+$")


def db_connect() -> sqlite3.Connection:
    DB_PATH.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(DB_PATH, timeout=15)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA foreign_keys = ON")
    connection.execute("PRAGMA journal_mode = WAL")
    return connection


def password_hash(password: str, salt: bytes | None = None) -> str:
    salt = salt or secrets.token_bytes(16)
    digest = hashlib.scrypt(password.encode("utf-8"), salt=salt, n=2**14, r=8, p=1)
    return f"scrypt${salt.hex()}${digest.hex()}"


def password_matches(password: str, encoded: str) -> bool:
    try:
        algorithm, salt_hex, expected = encoded.split("$", 2)
        if algorithm != "scrypt":
            return False
        actual = password_hash(password, bytes.fromhex(salt_hex)).split("$", 2)[2]
        return hmac.compare_digest(actual, expected)
    except (ValueError, TypeError):
        return False


def initialize_database() -> None:
    with db_connect() as db:
        db.executescript(
            """
            CREATE TABLE IF NOT EXISTS accounts (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL UNIQUE COLLATE NOCASE,
                password_hash TEXT NOT NULL,
                role TEXT NOT NULL DEFAULT 'student' CHECK (role IN ('student', 'admin')),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
            );
            CREATE TABLE IF NOT EXISTS sessions (
                token_hash TEXT PRIMARY KEY,
                account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                expires_at INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
            );
            CREATE TABLE IF NOT EXISTS enrollments (
                id INTEGER PRIMARY KEY,
                account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                course_id TEXT NOT NULL,
                course_title TEXT NOT NULL,
                progress INTEGER NOT NULL DEFAULT 0 CHECK (progress BETWEEN 0 AND 100),
                enrolled_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                UNIQUE(account_id, course_id)
            );
            CREATE TABLE IF NOT EXISTS contact_messages (
                id INTEGER PRIMARY KEY,
                name TEXT NOT NULL,
                email TEXT NOT NULL,
                message TEXT NOT NULL,
                is_read INTEGER NOT NULL DEFAULT 0,
                received_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
            );
            CREATE TABLE IF NOT EXISTS learning_activity (
                id INTEGER PRIMARY KEY,
                account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                activity_type TEXT NOT NULL,
                detail TEXT NOT NULL,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
            );
            CREATE TABLE IF NOT EXISTS recent_videos (
                id INTEGER PRIMARY KEY,
                account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                course_id TEXT NOT NULL,
                course_title TEXT NOT NULL,
                course_href TEXT NOT NULL,
                watched_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
            );
            CREATE INDEX IF NOT EXISTS idx_sessions_expiry ON sessions(expires_at);
            CREATE INDEX IF NOT EXISTS idx_enrollments_account ON enrollments(account_id);
            CREATE INDEX IF NOT EXISTS idx_messages_received ON contact_messages(received_at);
            CREATE INDEX IF NOT EXISTS idx_activity_account ON learning_activity(account_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_recent_videos_account ON recent_videos(account_id, watched_at);
            """
        )
        admin_email = os.environ.get("ADMIN_EMAIL", "").strip().lower()
        admin_password = os.environ.get("ADMIN_PASSWORD", "")
        if admin_email and admin_password:
            existing = db.execute("SELECT id FROM accounts WHERE email = ?", (admin_email,)).fetchone()
            encoded = password_hash(admin_password)
            if existing:
                db.execute(
                    "UPDATE accounts SET password_hash = ?, role = 'admin' WHERE id = ?",
                    (encoded, existing["id"]),
                )
            else:
                db.execute(
                    "INSERT INTO accounts(name,email,password_hash,role) VALUES(?,?,?,'admin')",
                    ("TestAtlas Admin", admin_email, encoded),
                )


class TestAtlasHandler(BaseHTTPRequestHandler):
    server_version = "TestAtlas/1.0"

    def log_message(self, fmt: str, *args: object) -> None:
        # Keep contact text, passwords, session cookies, and query data out of logs.
        path = urlsplit(self.path).path
        print(f"{self.log_date_time_string()} {self.command} {path} - {args[1] if len(args) > 1 else ''}")

    def end_headers(self) -> None:
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "strict-origin-when-cross-origin")
        self.send_header("X-Frame-Options", "DENY")
        super().end_headers()

    def send_json(self, status: int, payload: dict, extra_headers: list[tuple[str, str]] | None = None) -> None:
        body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        for name, value in extra_headers or []:
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(body)

    def read_json(self) -> dict:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError as exc:
            raise ValueError("Invalid request length") from exc
        if length <= 0 or length > MAX_BODY:
            raise ValueError("Request body is missing or too large")
        try:
            value = json.loads(self.rfile.read(length).decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise ValueError("Request body must be valid JSON") from exc
        if not isinstance(value, dict):
            raise ValueError("Request body must be a JSON object")
        return value

    def check_same_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        forwarded_proto = self.headers.get("X-Forwarded-Proto", "").split(",")[0].strip()
        scheme = forwarded_proto or ("https" if getattr(self.connection, "cipher", None) else "http")
        host = self.headers.get("Host", "")
        return origin.rstrip("/").lower() == f"{scheme}://{host}".rstrip("/").lower()

    def get_current_account(self, required_role: str | None = None) -> sqlite3.Row | None:
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        session = cookie.get("testatlas_session")
        if not session:
            return None
        token_hash = hashlib.sha256(session.value.encode("utf-8")).hexdigest()
        with db_connect() as db:
            row = db.execute(
                "SELECT a.* FROM sessions s JOIN accounts a ON a.id=s.account_id "
                "WHERE s.token_hash=? AND s.expires_at>?",
                (token_hash, int(time.time())),
            ).fetchone()
        if row and (required_role is None or row["role"] == required_role):
            return row
        return None

    def create_session(self, account_id: int) -> tuple[str, str]:
        raw_token = secrets.token_urlsafe(32)
        token_hash = hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
        expiry = int(time.time()) + SESSION_SECONDS
        with db_connect() as db:
            db.execute("DELETE FROM sessions WHERE expires_at <= ?", (int(time.time()),))
            db.execute("INSERT INTO sessions(token_hash, account_id, expires_at) VALUES(?,?,?)", (token_hash, account_id, expiry))
        secure = "; Secure" if self.headers.get("X-Forwarded-Proto", "").lower().startswith("https") else ""
        cookie = f"testatlas_session={raw_token}; HttpOnly; SameSite=Lax; Path=/; Max-Age={SESSION_SECONDS}{secure}"
        return cookie, ""

    def record_activity(self, account_id: int, kind: str, detail: str) -> None:
        with db_connect() as db:
            db.execute("INSERT INTO learning_activity(account_id, activity_type, detail) VALUES(?,?,?)", (account_id, kind[:40], detail[:240]))

    def do_GET(self) -> None:
        path = unquote(urlsplit(self.path).path)
        if path == "/api/health":
            self.send_json(HTTPStatus.OK, {"ok": True, "database": "sqlite"})
            return
        if path == "/api/me":
            account = self.get_current_account()
            if not account:
                self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in to continue"})
            else:
                self.send_json(HTTPStatus.OK, {"account": {"id": account["id"], "name": account["name"], "email": account["email"], "role": account["role"]}})
            return
        if path == "/api/dashboard":
            account = self.get_current_account("student")
            if not account:
                self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in to view your dashboard"})
                return
            with db_connect() as db:
                enrollments = [dict(row) for row in db.execute("SELECT course_id AS id, course_title AS title, progress, enrolled_at, updated_at FROM enrollments WHERE account_id=? ORDER BY updated_at DESC", (account["id"],))]
                activity = [dict(row) for row in db.execute("SELECT activity_type AS type, detail, created_at AS date FROM learning_activity WHERE account_id=? AND created_at >= datetime('now','-30 days') ORDER BY id DESC LIMIT 100", (account["id"],))]
                videos = [dict(row) for row in db.execute("SELECT title,course_title AS course,course_id AS courseId,course_href AS href,watched_at AS watchedAt FROM recent_videos WHERE account_id=? ORDER BY watched_at DESC LIMIT 6", (account["id"],))]
            self.send_json(HTTPStatus.OK, {"account": {"name": account["name"], "email": account["email"]}, "courses": enrollments, "activity": activity, "recentVideos": videos})
            return
        if path == "/api/admin/overview":
            if not self.get_current_account("admin"):
                self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Admin sign-in required"})
                return
            with db_connect() as db:
                accounts = [dict(row) for row in db.execute("SELECT id,name,email,role,created_at FROM accounts ORDER BY created_at DESC")]
                enrollments = [dict(row) for row in db.execute("SELECT e.id, e.course_id, e.course_title, e.progress, e.enrolled_at, a.id AS account_id, a.name AS student_name, a.email AS student_email FROM enrollments e JOIN accounts a ON a.id=e.account_id ORDER BY e.enrolled_at DESC")]
                messages = [dict(row) for row in db.execute("SELECT id,name,email,message,is_read,received_at FROM contact_messages ORDER BY received_at DESC")]
            self.send_json(HTTPStatus.OK, {"accounts": accounts, "enrollments": enrollments, "messages": messages})
            return
        if path.startswith("/api/"):
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "API endpoint not found"})
            return
        self.serve_file(path)

    def do_POST(self) -> None:
        path = unquote(urlsplit(self.path).path)
        if not self.check_same_origin():
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "Cross-origin request blocked"})
            return
        try:
            data = self.read_json()
        except ValueError as exc:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path == "/api/accounts":
            self.signup(data)
        elif path == "/api/sessions":
            self.login(data, admin_only=False)
        elif path == "/api/admin/sessions":
            self.login(data, admin_only=True)
        elif path == "/api/logout":
            self.logout()
        elif path == "/api/enrollments":
            self.enroll(data)
        elif path == "/api/contact":
            self.save_contact(data)
        elif path == "/api/videos/recent":
            self.save_recent_video(data)
        else:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "API endpoint not found"})

    def do_PUT(self) -> None:
        path = unquote(urlsplit(self.path).path)
        if not self.check_same_origin():
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "Cross-origin request blocked"})
            return
        try:
            data = self.read_json()
        except ValueError as exc:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": str(exc)})
            return
        if path == "/api/enrollments/progress":
            self.update_progress(data)
        else:
            match = re.fullmatch(r"/api/admin/messages/(\d+)", path)
            if match:
                self.update_message(int(match.group(1)), data)
            else:
                self.send_json(HTTPStatus.NOT_FOUND, {"error": "API endpoint not found"})

    def do_DELETE(self) -> None:
        if not self.check_same_origin():
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "Cross-origin request blocked"})
            return
        path = unquote(urlsplit(self.path).path)
        match = re.fullmatch(r"/api/admin/messages/(\d+)", path)
        if not match:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "API endpoint not found"})
            return
        if not self.get_current_account("admin"):
            self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Admin sign-in required"})
            return
        with db_connect() as db:
            db.execute("DELETE FROM contact_messages WHERE id=?", (int(match.group(1)),))
        self.send_json(HTTPStatus.OK, {"ok": True})

    def signup(self, data: dict) -> None:
        name = str(data.get("name", "")).strip()
        email = str(data.get("email", "")).strip().lower()
        password = str(data.get("password", ""))
        if not name or len(name) > 100 or not EMAIL_RE.fullmatch(email) or len(email) > 254 or len(password) < 8:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Enter a name, valid email, and password with at least 8 characters"})
            return
        try:
            with db_connect() as db:
                cursor = db.execute("INSERT INTO accounts(name,email,password_hash) VALUES(?,?,?)", (name, email, password_hash(password)))
                account_id = cursor.lastrowid
        except sqlite3.IntegrityError:
            self.send_json(HTTPStatus.CONFLICT, {"error": "An account with this email already exists. Sign in instead."})
            return
        cookie, _ = self.create_session(account_id)
        self.send_json(HTTPStatus.CREATED, {"account": {"id": account_id, "name": name, "email": email, "role": "student"}}, [("Set-Cookie", cookie)])

    def login(self, data: dict, admin_only: bool) -> None:
        email = str(data.get("email", "")).strip().lower()
        password = str(data.get("password", ""))
        with db_connect() as db:
            account = db.execute("SELECT * FROM accounts WHERE email=?", (email,)).fetchone()
        valid = account and password_matches(password, account["password_hash"])
        if not valid or (admin_only and account["role"] != "admin"):
            self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Email or password is incorrect"})
            return
        cookie, _ = self.create_session(account["id"])
        self.send_json(HTTPStatus.OK, {"account": {"id": account["id"], "name": account["name"], "email": account["email"], "role": account["role"]}}, [("Set-Cookie", cookie)])

    def logout(self) -> None:
        cookie = SimpleCookie(self.headers.get("Cookie", ""))
        session = cookie.get("testatlas_session")
        if session:
            token_hash = hashlib.sha256(session.value.encode("utf-8")).hexdigest()
            with db_connect() as db:
                db.execute("DELETE FROM sessions WHERE token_hash=?", (token_hash,))
        self.send_json(HTTPStatus.OK, {"ok": True}, [("Set-Cookie", "testatlas_session=; HttpOnly; SameSite=Lax; Path=/; Max-Age=0")])

    def enroll(self, data: dict) -> None:
        account = self.get_current_account("student")
        if not account:
            self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Create an account or sign in before enrolling"})
            return
        course_id = re.sub(r"[^a-z0-9-]", "", str(data.get("courseId", "")).lower())[:100]
        title = str(data.get("courseTitle", "")).strip()[:160]
        if not course_id or not title:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Course details are required"})
            return
        with db_connect() as db:
            db.execute("INSERT INTO enrollments(account_id,course_id,course_title) VALUES(?,?,?) ON CONFLICT(account_id,course_id) DO NOTHING", (account["id"], course_id, title))
            enrollment = db.execute("SELECT * FROM enrollments WHERE account_id=? AND course_id=?", (account["id"], course_id)).fetchone()
            db.execute("INSERT INTO learning_activity(account_id,activity_type,detail) VALUES(?,'enrolled',?)", (account["id"], title))
        self.send_json(HTTPStatus.OK, {"enrollment": dict(enrollment)})

    def update_progress(self, data: dict) -> None:
        account = self.get_current_account("student")
        if not account:
            self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in to update course progress"})
            return
        course_id = re.sub(r"[^a-z0-9-]", "", str(data.get("courseId", "")).lower())[:100]
        try:
            progress = max(0, min(100, int(data.get("progress", 0))))
        except (TypeError, ValueError):
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Progress must be a number"})
            return
        with db_connect() as db:
            row = db.execute("SELECT course_title FROM enrollments WHERE account_id=? AND course_id=?", (account["id"], course_id)).fetchone()
            if not row:
                self.send_json(HTTPStatus.NOT_FOUND, {"error": "Enroll in this course first"})
                return
            db.execute("UPDATE enrollments SET progress=?,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE account_id=? AND course_id=?", (progress, account["id"], course_id))
            db.execute("INSERT INTO learning_activity(account_id,activity_type,detail) VALUES(?,'lesson',?)", (account["id"], f"{row['course_title']}: progress {progress}%"))
        self.send_json(HTTPStatus.OK, {"ok": True, "progress": progress})

    def save_contact(self, data: dict) -> None:
        name = str(data.get("name", "")).strip()[:100]
        email = str(data.get("email", "")).strip()[:254]
        message = str(data.get("message", "")).strip()
        if not name or not EMAIL_RE.fullmatch(email) or not message or len(message) > 10000:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Enter your name, valid email, and a message under 10,000 characters"})
            return
        with db_connect() as db:
            cursor = db.execute("INSERT INTO contact_messages(name,email,message) VALUES(?,?,?)", (name, email, message))
        self.send_json(HTTPStatus.CREATED, {"ok": True, "id": cursor.lastrowid})

    def save_recent_video(self, data: dict) -> None:
        account = self.get_current_account("student")
        if not account:
            self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in to save learning activity"})
            return
        detail = str(data.get("title", "Course video")).strip()[:200]
        course_id = re.sub(r"[^a-z0-9-]", "", str(data.get("courseId", "")).lower())[:100]
        course_title = str(data.get("courseTitle", "QA learning")).strip()[:160]
        course_href = str(data.get("courseHref", "")).strip()[:240]
        if not re.fullmatch(r"course-[a-z0-9-]+\.html", course_href, flags=re.IGNORECASE):
            course_href = ""
        with db_connect() as db:
            db.execute("INSERT INTO recent_videos(account_id,title,course_id,course_title,course_href) VALUES(?,?,?,?,?)", (account["id"], detail, course_id, course_title, course_href))
            db.execute("INSERT INTO learning_activity(account_id,activity_type,detail) VALUES(?,'video',?)", (account["id"], detail))
        self.send_json(HTTPStatus.CREATED, {"ok": True})

    def update_message(self, message_id: int, data: dict) -> None:
        if not self.get_current_account("admin"):
            self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Admin sign-in required"})
            return
        is_read = 1 if data.get("read") is True else 0
        with db_connect() as db:
            cursor = db.execute("UPDATE contact_messages SET is_read=? WHERE id=?", (is_read, message_id))
        if cursor.rowcount == 0:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Message not found"})
            return
        self.send_json(HTTPStatus.OK, {"ok": True})

    def serve_file(self, request_path: str) -> None:
        relative = request_path.lstrip("/") or "index.html"
        target = (ROOT / relative).resolve()
        if ROOT not in target.parents and target != ROOT:
            self.send_error(HTTPStatus.FORBIDDEN)
            return
        protected_artifacts = {DB_PATH, Path(f"{DB_PATH}-wal"), Path(f"{DB_PATH}-shm")}
        protected_data = target in protected_artifacts or DATA_DIR == target or DATA_DIR in target.parents
        if protected_data or any(part.startswith(".") for part in target.relative_to(ROOT).parts) or target.name in {"server.py", "README_DATABASE.md"}:
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        if target.is_dir():
            target = target / "index.html"
        if not target.is_file():
            self.send_error(HTTPStatus.NOT_FOUND)
            return
        content = target.read_bytes()
        content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
        if content_type.startswith("text/") or content_type in {"application/javascript", "application/json"}:
            content_type += "; charset=utf-8"
        self.send_response(HTTPStatus.OK)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(content)))
        self.send_header("Cache-Control", "no-cache")
        self.end_headers()
        self.wfile.write(content)

    def do_HEAD(self) -> None:
        path = unquote(urlsplit(self.path).path)
        if path.startswith("/api/"):
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "API endpoint not found"})
        else:
            self.serve_file(path)


def main() -> None:
    initialize_database()
    if not (os.environ.get("ADMIN_EMAIL") and os.environ.get("ADMIN_PASSWORD")):
        print("Admin is not bootstrapped. Set ADMIN_EMAIL and ADMIN_PASSWORD before starting the service.")
    print(f"TestAtlas serving on http://localhost:{PORT}; SQLite database: {DB_PATH}")
    server = ThreadingHTTPServer((HOST, PORT), TestAtlasHandler)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("Stopping TestAtlas server")
    finally:
        server.server_close()


if __name__ == "__main__":
    main()
