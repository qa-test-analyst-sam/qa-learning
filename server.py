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
UPLOAD_DIR = Path(os.environ.get("TESTATLAS_UPLOAD_DIR", DB_PATH.parent / "uploads")).resolve()
HOST = os.environ.get("HOST", "0.0.0.0")
PORT = int(os.environ.get("PORT", "8000"))
SESSION_SECONDS = 60 * 60 * 24 * 14
MAX_BODY = 20 * 1024 * 1024
MAX_UPLOAD = 100 * 1024 * 1024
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
            CREATE TABLE IF NOT EXISTS courses (
                id TEXT PRIMARY KEY,
                title TEXT NOT NULL,
                description TEXT NOT NULL DEFAULT '',
                instructor TEXT NOT NULL DEFAULT '',
                duration TEXT NOT NULL DEFAULT '',
                topic TEXT NOT NULL DEFAULT '',
                tools TEXT NOT NULL DEFAULT '',
                difficulty TEXT NOT NULL DEFAULT 'beginner' CHECK (difficulty IN ('beginner','intermediate','advanced')),
                prerequisites TEXT NOT NULL DEFAULT '',
                objectives TEXT NOT NULL DEFAULT '',
                price_type TEXT NOT NULL DEFAULT 'free' CHECK (price_type IN ('free','premium')),
                status TEXT NOT NULL DEFAULT 'draft' CHECK (status IN ('draft','published')),
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                updated_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
            );
            CREATE TABLE IF NOT EXISTS course_modules (
                id INTEGER PRIMARY KEY,
                course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                position INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS lessons (
                id INTEGER PRIMARY KEY,
                module_id INTEGER NOT NULL REFERENCES course_modules(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                content TEXT NOT NULL DEFAULT '',
                video_url TEXT NOT NULL DEFAULT '',
                position INTEGER NOT NULL DEFAULT 0
            );
            CREATE TABLE IF NOT EXISTS lesson_materials (
                id INTEGER PRIMARY KEY,
                lesson_id INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                file_name TEXT NOT NULL,
                stored_name TEXT NOT NULL UNIQUE,
                content_type TEXT NOT NULL,
                size INTEGER NOT NULL,
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
            );
            CREATE TABLE IF NOT EXISTS quizzes (
                id INTEGER PRIMARY KEY,
                lesson_id INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                questions_json TEXT NOT NULL DEFAULT '[]',
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
            );
            CREATE TABLE IF NOT EXISTS quiz_attempts (
                id INTEGER PRIMARY KEY,
                quiz_id INTEGER NOT NULL REFERENCES quizzes(id) ON DELETE CASCADE,
                account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                score INTEGER NOT NULL,
                total INTEGER NOT NULL,
                answers_json TEXT NOT NULL DEFAULT '[]',
                attempted_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
            );
            CREATE TABLE IF NOT EXISTS lesson_completions (
                id INTEGER PRIMARY KEY,
                lesson_id INTEGER NOT NULL REFERENCES lessons(id) ON DELETE CASCADE,
                account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                completed_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                UNIQUE(lesson_id, account_id)
            );
            CREATE TABLE IF NOT EXISTS assignments (
                id INTEGER PRIMARY KEY,
                course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
                title TEXT NOT NULL,
                instructions TEXT NOT NULL DEFAULT '',
                due_date TEXT NOT NULL DEFAULT '',
                created_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now'))
            );
            CREATE TABLE IF NOT EXISTS assignment_submissions (
                id INTEGER PRIMARY KEY,
                assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE,
                account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                response TEXT NOT NULL DEFAULT '',
                submitted_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                status TEXT NOT NULL DEFAULT 'submitted' CHECK (status IN ('submitted','reviewed')),
                grade TEXT NOT NULL DEFAULT '',
                feedback TEXT NOT NULL DEFAULT '',
                UNIQUE(assignment_id, account_id)
            );
            CREATE TABLE IF NOT EXISTS certificates (
                id INTEGER PRIMARY KEY,
                account_id INTEGER NOT NULL REFERENCES accounts(id) ON DELETE CASCADE,
                course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
                certificate_no TEXT NOT NULL UNIQUE,
                issued_at TEXT NOT NULL DEFAULT (strftime('%Y-%m-%dT%H:%M:%fZ','now')),
                UNIQUE(account_id, course_id)
            );
            CREATE INDEX IF NOT EXISTS idx_sessions_expiry ON sessions(expires_at);
            CREATE INDEX IF NOT EXISTS idx_enrollments_account ON enrollments(account_id);
            CREATE INDEX IF NOT EXISTS idx_messages_received ON contact_messages(received_at);
            CREATE INDEX IF NOT EXISTS idx_activity_account ON learning_activity(account_id, created_at);
            CREATE INDEX IF NOT EXISTS idx_recent_videos_account ON recent_videos(account_id, watched_at);
            CREATE INDEX IF NOT EXISTS idx_course_modules_course ON course_modules(course_id, position);
            CREATE INDEX IF NOT EXISTS idx_lessons_module ON lessons(module_id, position);
            CREATE INDEX IF NOT EXISTS idx_assignments_course ON assignments(course_id);
            CREATE INDEX IF NOT EXISTS idx_submissions_status ON assignment_submissions(status, submitted_at);
            CREATE INDEX IF NOT EXISTS idx_quiz_attempts_student ON quiz_attempts(account_id, attempted_at);
            CREATE INDEX IF NOT EXISTS idx_lesson_completions_student ON lesson_completions(account_id, completed_at);
            """
        )
        course_columns = {row[1] for row in db.execute("PRAGMA table_info(courses)")}
        if "tools" not in course_columns:
            db.execute("ALTER TABLE courses ADD COLUMN tools TEXT NOT NULL DEFAULT ''")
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

    @staticmethod
    def course_bundle(db: sqlite3.Connection, course: sqlite3.Row, public_view: bool = False, student_id: int | None = None) -> dict:
        bundle = dict(course)
        bundle["modules"] = []
        bundle["enrolled"] = bool(student_id and db.execute("SELECT 1 FROM enrollments WHERE account_id=? AND course_id=?", (student_id, course["id"])).fetchone())
        for module_row in db.execute("SELECT * FROM course_modules WHERE course_id=? ORDER BY position,id", (course["id"],)):
            module = dict(module_row)
            module["lessons"] = []
            for lesson_row in db.execute("SELECT * FROM lessons WHERE module_id=? ORDER BY position,id", (module["id"],)):
                lesson = dict(lesson_row)
                lesson["completed"] = bool(student_id and db.execute("SELECT 1 FROM lesson_completions WHERE lesson_id=? AND account_id=?", (lesson["id"], student_id)).fetchone())
                lesson["materials"] = [dict(row) for row in db.execute("SELECT id,title,file_name,content_type,size,created_at,'/uploads/' || stored_name AS url FROM lesson_materials WHERE lesson_id=? ORDER BY id", (lesson["id"],))]
                lesson["quizzes"] = [{**dict(row), "questions": json.loads(row["questions_json"])} for row in db.execute("SELECT id,title,questions_json FROM quizzes WHERE lesson_id=? ORDER BY id", (lesson["id"],))]
                if public_view:
                    for quiz in lesson["quizzes"]:
                        quiz["questions"] = [{key: value for key, value in question.items() if key != "answer"} for question in quiz["questions"]]
                module["lessons"].append(lesson)
            bundle["modules"].append(module)
        return bundle

    def admin_required(self) -> bool:
        if self.get_current_account("admin"):
            return True
        self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Admin sign-in required"})
        return False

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
        upload_match = re.fullmatch(r"/uploads/([a-f0-9]{32}-[a-zA-Z0-9._-]+)", path)
        if upload_match:
            target = (UPLOAD_DIR / upload_match.group(1)).resolve()
            if UPLOAD_DIR not in target.parents or not target.is_file():
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            with db_connect() as db:
                material = db.execute("SELECT c.status FROM lesson_materials lm JOIN lessons l ON l.id=lm.lesson_id JOIN course_modules m ON m.id=l.module_id JOIN courses c ON c.id=m.course_id WHERE lm.stored_name=?", (upload_match.group(1),)).fetchone()
            if not material or (material["status"] != "published" and not self.get_current_account("admin")):
                self.send_error(HTTPStatus.NOT_FOUND)
                return
            content = target.read_bytes()
            content_type = mimetypes.guess_type(target.name)[0] or "application/octet-stream"
            self.send_response(HTTPStatus.OK)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(content)))
            self.send_header("X-Content-Type-Options", "nosniff")
            self.send_header("Content-Disposition", "attachment; filename*=UTF-8''" + target.name.split("-", 1)[1])
            self.end_headers()
            self.wfile.write(content)
            return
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
        if path == "/api/courses":
            with db_connect() as db:
                courses = [dict(row) for row in db.execute("SELECT * FROM courses WHERE status='published' ORDER BY updated_at DESC")]
            self.send_json(HTTPStatus.OK, {"courses": courses})
            return
        course_match = re.fullmatch(r"/api/courses/([a-z0-9-]+)", path)
        if course_match:
            student = self.get_current_account("student")
            with db_connect() as db:
                course = db.execute("SELECT * FROM courses WHERE id=? AND status='published'", (course_match.group(1),)).fetchone()
                bundle = self.course_bundle(db, course, public_view=True, student_id=student["id"] if student else None) if course else None
            if not bundle:
                self.send_json(HTTPStatus.NOT_FOUND, {"error": "Course not found"})
            else:
                self.send_json(HTTPStatus.OK, {"course": bundle})
            return
        if path == "/api/assignments":
            account = self.get_current_account("student")
            if not account:
                self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in to view assignments"})
                return
            with db_connect() as db:
                assignments = [dict(row) for row in db.execute("SELECT a.id,a.title,a.instructions,a.due_date,c.title AS course_title,s.status,s.grade,s.feedback,s.submitted_at FROM assignments a JOIN courses c ON c.id=a.course_id LEFT JOIN assignment_submissions s ON s.assignment_id=a.id AND s.account_id=? WHERE c.status='published' ORDER BY a.due_date,a.id", (account["id"],))]
            self.send_json(HTTPStatus.OK, {"assignments": assignments})
            return
        if path == "/api/student/certificates":
            account = self.get_current_account("student")
            if not account:
                self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in to view certificates"})
                return
            with db_connect() as db:
                certificates = [dict(row) for row in db.execute("SELECT x.certificate_no,x.issued_at,c.title AS course_title FROM certificates x JOIN courses c ON c.id=x.course_id WHERE x.account_id=? ORDER BY x.issued_at DESC", (account["id"],))]
            self.send_json(HTTPStatus.OK, {"certificates": certificates})
            return
        if path.startswith("/api/admin/") and not self.admin_required():
            return
        if path == "/api/admin/courses":
            with db_connect() as db:
                courses = [dict(row) for row in db.execute("SELECT c.*, (SELECT COUNT(*) FROM enrollments e WHERE e.course_id=c.id) AS enrollment_count FROM courses c ORDER BY c.updated_at DESC")]
            self.send_json(HTTPStatus.OK, {"courses": courses})
            return
        admin_course_match = re.fullmatch(r"/api/admin/courses/([a-z0-9-]+)", path)
        if admin_course_match:
            with db_connect() as db:
                course = db.execute("SELECT * FROM courses WHERE id=?", (admin_course_match.group(1),)).fetchone()
                bundle = self.course_bundle(db, course) if course else None
            if not bundle:
                self.send_json(HTTPStatus.NOT_FOUND, {"error": "Course not found"})
            else:
                self.send_json(HTTPStatus.OK, {"course": bundle})
            return
        if path == "/api/admin/assignments":
            with db_connect() as db:
                assignments = [dict(row) for row in db.execute("SELECT a.id,a.title,a.instructions,a.due_date,c.title AS course_title,COUNT(s.id) AS submissions,SUM(CASE WHEN s.status='submitted' THEN 1 ELSE 0 END) AS pending FROM assignments a JOIN courses c ON c.id=a.course_id LEFT JOIN assignment_submissions s ON s.assignment_id=a.id GROUP BY a.id ORDER BY a.due_date,a.id")]
                submissions = [dict(row) for row in db.execute("SELECT s.id,s.response,s.submitted_at,s.status,s.grade,s.feedback,a.title AS assignment_title,c.title AS course_title,u.name AS student_name,u.email AS student_email FROM assignment_submissions s JOIN assignments a ON a.id=s.assignment_id JOIN courses c ON c.id=a.course_id JOIN accounts u ON u.id=s.account_id ORDER BY CASE s.status WHEN 'submitted' THEN 0 ELSE 1 END,s.submitted_at DESC")]
            self.send_json(HTTPStatus.OK, {"assignments": assignments, "submissions": submissions})
            return
        if path == "/api/admin/certificates":
            with db_connect() as db:
                certificates = [dict(row) for row in db.execute("SELECT x.id,x.certificate_no,x.issued_at,u.name AS student_name,u.email AS student_email,c.title AS course_title FROM certificates x JOIN accounts u ON u.id=x.account_id JOIN courses c ON c.id=x.course_id ORDER BY x.issued_at DESC")]
                students = [dict(row) for row in db.execute("SELECT id,name,email FROM accounts WHERE role='student' ORDER BY name")]
                courses = [dict(row) for row in db.execute("SELECT id,title FROM courses ORDER BY title")]
            self.send_json(HTTPStatus.OK, {"certificates": certificates, "students": students, "courses": courses})
            return
        if path == "/api/admin/reports":
            with db_connect() as db:
                reports = [dict(row) for row in db.execute("SELECT c.id,c.title,c.status,COUNT(DISTINCT e.account_id) AS students,ROUND(AVG(e.progress),1) AS average_progress,COUNT(DISTINCT a.id) AS assignments,COUNT(DISTINCT s.id) AS submissions,COUNT(DISTINCT qa.id) AS quiz_attempts FROM courses c LEFT JOIN enrollments e ON e.course_id=c.id LEFT JOIN assignments a ON a.course_id=c.id LEFT JOIN assignment_submissions s ON s.assignment_id=a.id LEFT JOIN course_modules m ON m.course_id=c.id LEFT JOIN lessons l ON l.module_id=m.id LEFT JOIN quizzes q ON q.lesson_id=l.id LEFT JOIN quiz_attempts qa ON qa.quiz_id=q.id GROUP BY c.id ORDER BY students DESC,c.title")]
            self.send_json(HTTPStatus.OK, {"reports": reports})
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
                assignments = [dict(row) for row in db.execute("SELECT a.id,a.title,a.instructions,a.due_date,c.title AS course_title,s.status,s.grade,s.feedback,s.response FROM assignments a JOIN courses c ON c.id=a.course_id JOIN enrollments e ON e.course_id=a.course_id AND e.account_id=? LEFT JOIN assignment_submissions s ON s.assignment_id=a.id AND s.account_id=? WHERE c.status='published' ORDER BY a.due_date,a.id", (account["id"], account["id"]))]
                certificates = [dict(row) for row in db.execute("SELECT x.certificate_no,x.issued_at,c.title AS course_title FROM certificates x JOIN courses c ON c.id=x.course_id WHERE x.account_id=? ORDER BY x.issued_at DESC", (account["id"],))]
                enrollments = [dict(row, href=(f"course-view.html?course={row['id']}" if db.execute("SELECT 1 FROM courses WHERE id=?", (row["id"],)).fetchone() else f"course-{row['id']}.html")) for row in enrollments]
            self.send_json(HTTPStatus.OK, {"account": {"name": account["name"], "email": account["email"]}, "courses": enrollments, "activity": activity, "recentVideos": videos, "assignments": assignments, "certificates": certificates})
            return
        if path == "/api/admin/overview":
            if not self.get_current_account("admin"):
                self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Admin sign-in required"})
                return
            with db_connect() as db:
                accounts = [dict(row) for row in db.execute("SELECT id,name,email,role,created_at FROM accounts ORDER BY created_at DESC")]
                enrollments = [dict(row) for row in db.execute("SELECT e.id, e.course_id, e.course_title, e.progress, e.enrolled_at, a.id AS account_id, a.name AS student_name, a.email AS student_email FROM enrollments e JOIN accounts a ON a.id=e.account_id ORDER BY e.enrolled_at DESC")]
                messages = [dict(row) for row in db.execute("SELECT id,name,email,message,is_read,received_at FROM contact_messages ORDER BY received_at DESC")]
                counts = dict(db.execute("SELECT (SELECT COUNT(*) FROM courses) AS courses,(SELECT COUNT(*) FROM courses WHERE status='published') AS published_courses,(SELECT COUNT(*) FROM assignments) AS assignments,(SELECT COUNT(*) FROM assignment_submissions WHERE status='submitted') AS pending_submissions,(SELECT COUNT(*) FROM certificates) AS certificates").fetchone())
            self.send_json(HTTPStatus.OK, {"accounts": accounts, "enrollments": enrollments, "messages": messages, "counts": counts})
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
        upload_match = re.fullmatch(r"/api/admin/lessons/(\d+)/materials", path)
        if upload_match:
            if self.admin_required():
                self.upload_material(int(upload_match.group(1)))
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
        elif path == "/api/admin/courses":
            self.create_course(data)
        elif re.fullmatch(r"/api/admin/courses/[a-z0-9-]+/modules", path):
            self.create_module(path.split("/")[4], data)
        elif re.fullmatch(r"/api/admin/modules/\d+/lessons", path):
            self.create_lesson(int(path.split("/")[4]), data)
        elif re.fullmatch(r"/api/admin/lessons/\d+/quizzes", path):
            self.create_quiz(int(path.split("/")[4]), data)
        elif re.fullmatch(r"/api/admin/courses/[a-z0-9-]+/assignments", path):
            self.create_assignment(path.split("/")[4], data)
        elif path == "/api/admin/enrollments":
            self.create_enrollment(data)
        elif path == "/api/admin/certificates":
            self.issue_certificate(data)
        elif re.fullmatch(r"/api/assignments/\d+/submissions", path):
            self.submit_assignment(int(path.split("/")[3]), data)
        elif re.fullmatch(r"/api/quizzes/\d+/attempts", path):
            self.submit_quiz_attempt(int(path.split("/")[3]), data)
        elif re.fullmatch(r"/api/lessons/\d+/complete", path):
            self.complete_lesson(int(path.split("/")[3]))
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
            elif re.fullmatch(r"/api/admin/courses/[a-z0-9-]+", path):
                self.update_course(path.split("/")[4], data)
            elif re.fullmatch(r"/api/admin/modules/\d+", path):
                self.update_module(int(path.split("/")[4]), data)
            elif re.fullmatch(r"/api/admin/lessons/\d+", path):
                self.update_lesson(int(path.split("/")[4]), data)
            elif re.fullmatch(r"/api/admin/submissions/\d+", path):
                self.review_submission(int(path.split("/")[4]), data)
            elif re.fullmatch(r"/api/admin/enrollments/\d+", path):
                self.set_enrollment_progress(int(path.split("/")[4]), data)
            else:
                self.send_json(HTTPStatus.NOT_FOUND, {"error": "API endpoint not found"})

    def do_DELETE(self) -> None:
        if not self.check_same_origin():
            self.send_json(HTTPStatus.FORBIDDEN, {"error": "Cross-origin request blocked"})
            return
        path = unquote(urlsplit(self.path).path)
        match = re.fullmatch(r"/api/admin/messages/(\d+)", path)
        if not (match or re.fullmatch(r"/api/admin/(courses/[a-z0-9-]+|modules/\d+|lessons/\d+|materials/\d+|quizzes/\d+|assignments/\d+|enrollments/\d+|certificates/\d+)", path)):
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "API endpoint not found"})
            return
        if not self.admin_required():
            return
        with db_connect() as db:
            if match:
                db.execute("DELETE FROM contact_messages WHERE id=?", (int(match.group(1)),))
            elif "/courses/" in path:
                course_id = path.rsplit("/", 1)[1]
                files = db.execute("SELECT stored_name FROM lesson_materials lm JOIN lessons l ON l.id=lm.lesson_id JOIN course_modules m ON m.id=l.module_id WHERE m.course_id=?", (course_id,)).fetchall()
                for file in files:
                    (UPLOAD_DIR / file["stored_name"]).unlink(missing_ok=True)
                db.execute("DELETE FROM enrollments WHERE course_id=?", (course_id,))
                db.execute("DELETE FROM courses WHERE id=?", (course_id,))
            elif "/modules/" in path:
                files = db.execute("SELECT stored_name FROM lesson_materials lm JOIN lessons l ON l.id=lm.lesson_id WHERE l.module_id=?", (int(path.rsplit("/", 1)[1]),)).fetchall()
                for file in files:
                    (UPLOAD_DIR / file["stored_name"]).unlink(missing_ok=True)
                db.execute("DELETE FROM course_modules WHERE id=?", (int(path.rsplit("/", 1)[1]),))
            elif "/lessons/" in path:
                files = db.execute("SELECT stored_name FROM lesson_materials WHERE lesson_id=?", (int(path.rsplit("/", 1)[1]),)).fetchall()
                for file in files:
                    (UPLOAD_DIR / file["stored_name"]).unlink(missing_ok=True)
                db.execute("DELETE FROM lessons WHERE id=?", (int(path.rsplit("/", 1)[1]),))
            elif "/materials/" in path:
                material = db.execute("SELECT stored_name FROM lesson_materials WHERE id=?", (int(path.rsplit("/", 1)[1]),)).fetchone()
                db.execute("DELETE FROM lesson_materials WHERE id=?", (int(path.rsplit("/", 1)[1]),))
                if material:
                    (UPLOAD_DIR / material["stored_name"]).unlink(missing_ok=True)
            elif "/assignments/" in path:
                db.execute("DELETE FROM assignments WHERE id=?", (int(path.rsplit("/", 1)[1]),))
            elif "/quizzes/" in path:
                db.execute("DELETE FROM quizzes WHERE id=?", (int(path.rsplit("/", 1)[1]),))
            elif "/enrollments/" in path:
                db.execute("DELETE FROM enrollments WHERE id=?", (int(path.rsplit("/", 1)[1]),))
            elif "/certificates/" in path:
                db.execute("DELETE FROM certificates WHERE id=?", (int(path.rsplit("/", 1)[1]),))
        self.send_json(HTTPStatus.OK, {"ok": True})

    def create_course(self, data: dict) -> None:
        if not self.admin_required():
            return
        title = str(data.get("title", "")).strip()[:160]
        course_id = re.sub(r"[^a-z0-9-]+", "-", str(data.get("id") or title).lower()).strip("-")[:100]
        difficulty = str(data.get("difficulty", "beginner"))
        status = str(data.get("status", "draft"))
        price_type = str(data.get("price_type", "free"))
        if not title or not course_id or difficulty not in {"beginner", "intermediate", "advanced"} or status not in {"draft", "published"} or price_type not in {"free", "premium"}:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Enter a title and valid course difficulty, status, and price type"})
            return
        fields = (course_id, title, str(data.get("description", ""))[:5000], str(data.get("instructor", ""))[:120], str(data.get("duration", ""))[:80], str(data.get("topic", ""))[:100], str(data.get("tools", ""))[:300], difficulty, str(data.get("prerequisites", ""))[:2000], str(data.get("objectives", ""))[:3000], price_type, status)
        try:
            with db_connect() as db:
                db.execute("INSERT INTO courses(id,title,description,instructor,duration,topic,tools,difficulty,prerequisites,objectives,price_type,status) VALUES(?,?,?,?,?,?,?,?,?,?,?,?)", fields)
        except sqlite3.IntegrityError:
            self.send_json(HTTPStatus.CONFLICT, {"error": "A course already uses that ID"})
            return
        self.send_json(HTTPStatus.CREATED, {"id": course_id})

    def update_course(self, course_id: str, data: dict) -> None:
        if not self.admin_required():
            return
        title = str(data.get("title", "")).strip()[:160]
        difficulty = str(data.get("difficulty", "beginner"))
        status = str(data.get("status", "draft"))
        price_type = str(data.get("price_type", "free"))
        if not title or difficulty not in {"beginner", "intermediate", "advanced"} or status not in {"draft", "published"} or price_type not in {"free", "premium"}:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Enter a title and valid course difficulty, status, and price type"})
            return
        with db_connect() as db:
            result = db.execute("UPDATE courses SET title=?,description=?,instructor=?,duration=?,topic=?,tools=?,difficulty=?,prerequisites=?,objectives=?,price_type=?,status=?,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?", (title, str(data.get("description", ""))[:5000], str(data.get("instructor", ""))[:120], str(data.get("duration", ""))[:80], str(data.get("topic", ""))[:100], str(data.get("tools", ""))[:300], difficulty, str(data.get("prerequisites", ""))[:2000], str(data.get("objectives", ""))[:3000], price_type, status, course_id))
            if result.rowcount:
                db.execute("UPDATE enrollments SET course_title=? WHERE course_id=?", (title, course_id))
        self.send_json(HTTPStatus.OK if result.rowcount else HTTPStatus.NOT_FOUND, {"ok": bool(result.rowcount), **({} if result.rowcount else {"error": "Course not found"})})

    def create_module(self, course_id: str, data: dict) -> None:
        if not self.admin_required():
            return
        title = str(data.get("title", "")).strip()[:160]
        if not title:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Module title is required"})
            return
        with db_connect() as db:
            position = db.execute("SELECT COALESCE(MAX(position),0)+1 FROM course_modules WHERE course_id=?", (course_id,)).fetchone()[0]
            cursor = db.execute("INSERT INTO course_modules(course_id,title,position) SELECT ?,?,? WHERE EXISTS(SELECT 1 FROM courses WHERE id=?)", (course_id, title, position, course_id))
        if not cursor.rowcount:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Course not found"})
            return
        self.send_json(HTTPStatus.CREATED, {"id": cursor.lastrowid})

    def create_lesson(self, module_id: int, data: dict) -> None:
        if not self.admin_required():
            return
        title = str(data.get("title", "")).strip()[:160]
        if not title:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Lesson title is required"})
            return
        with db_connect() as db:
            position = db.execute("SELECT COALESCE(MAX(position),0)+1 FROM lessons WHERE module_id=?", (module_id,)).fetchone()[0]
            cursor = db.execute("INSERT INTO lessons(module_id,title,content,video_url,position) SELECT ?,?,?,?,? WHERE EXISTS(SELECT 1 FROM course_modules WHERE id=?)", (module_id, title, str(data.get("content", ""))[:20000], str(data.get("video_url", ""))[:1000], position, module_id))
        if not cursor.rowcount:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Module not found"})
            return
        self.send_json(HTTPStatus.CREATED, {"id": cursor.lastrowid})

    def create_quiz(self, lesson_id: int, data: dict) -> None:
        if not self.admin_required():
            return
        title = str(data.get("title", "")).strip()[:160]
        questions = data.get("questions", [])
        valid_questions = isinstance(questions, list) and 1 <= len(questions) <= 100 and all(isinstance(item, dict) and isinstance(item.get("question"), str) and isinstance(item.get("choices"), list) and item.get("choices") and isinstance(item.get("answer"), int) and 0 <= item["answer"] < len(item["choices"]) for item in questions)
        if not title or not valid_questions:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Provide a quiz title and questions with text, choices, and a valid answer index"})
            return
        with db_connect() as db:
            cursor = db.execute("INSERT INTO quizzes(lesson_id,title,questions_json) SELECT ?,?,? WHERE EXISTS(SELECT 1 FROM lessons WHERE id=?)", (lesson_id, title, json.dumps(questions, ensure_ascii=False), lesson_id))
        if not cursor.rowcount:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Lesson not found"})
            return
        self.send_json(HTTPStatus.CREATED, {"id": cursor.lastrowid})

    def upload_material(self, lesson_id: int) -> None:
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length <= 0 or length > MAX_UPLOAD:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Choose a file smaller than 100 MB"})
            return
        filename = unquote(self.headers.get("X-Filename", "material"))
        original_name = Path(filename).name[:180]
        extension = Path(original_name).suffix.lower()
        if extension not in {".pdf", ".doc", ".docx", ".ppt", ".pptx", ".mp4", ".webm", ".mov"}:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Upload a PDF, DOC, DOCX, PPT, PPTX, MP4, WEBM, or MOV file"})
            return
        with db_connect() as db:
            lesson = db.execute("SELECT id FROM lessons WHERE id=?", (lesson_id,)).fetchone()
        if not lesson:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Lesson not found"})
            return
        content = self.rfile.read(length)
        UPLOAD_DIR.mkdir(parents=True, exist_ok=True)
        stored_name = f"{secrets.token_hex(16)}-{re.sub(r'[^a-zA-Z0-9._-]', '_', original_name)}"
        target = UPLOAD_DIR / stored_name
        target.write_bytes(content)
        content_type = mimetypes.guess_type(original_name)[0] or "application/octet-stream"
        with db_connect() as db:
            cursor = db.execute("INSERT INTO lesson_materials(lesson_id,title,file_name,stored_name,content_type,size) VALUES(?,?,?,?,?,?)", (lesson_id, Path(original_name).stem[:160], original_name, stored_name, content_type, len(content)))
        self.send_json(HTTPStatus.CREATED, {"id": cursor.lastrowid, "url": f"/uploads/{stored_name}"})

    def create_assignment(self, course_id: str, data: dict) -> None:
        if not self.admin_required():
            return
        title = str(data.get("title", "")).strip()[:160]
        if not title:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Assignment title is required"})
            return
        with db_connect() as db:
            cursor = db.execute("INSERT INTO assignments(course_id,title,instructions,due_date) SELECT ?,?,?,? WHERE EXISTS(SELECT 1 FROM courses WHERE id=?)", (course_id, title, str(data.get("instructions", ""))[:10000], str(data.get("due_date", ""))[:40], course_id))
        if not cursor.rowcount:
            self.send_json(HTTPStatus.NOT_FOUND, {"error": "Course not found"})
            return
        self.send_json(HTTPStatus.CREATED, {"id": cursor.lastrowid})

    def create_enrollment(self, data: dict) -> None:
        if not self.admin_required():
            return
        try:
            account_id = int(data.get("account_id"))
        except (ValueError, TypeError):
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Select a student"})
            return
        course_id = str(data.get("course_id", ""))
        with db_connect() as db:
            course = db.execute("SELECT title FROM courses WHERE id=?", (course_id,)).fetchone()
            student = db.execute("SELECT id FROM accounts WHERE id=? AND role='student'", (account_id,)).fetchone()
            if not course or not student:
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Select a valid student and course"})
                return
            db.execute("INSERT INTO enrollments(account_id,course_id,course_title) VALUES(?,?,?) ON CONFLICT(account_id,course_id) DO NOTHING", (account_id, course_id, course["title"]))
        self.send_json(HTTPStatus.CREATED, {"ok": True})

    def set_enrollment_progress(self, enrollment_id: int, data: dict) -> None:
        if not self.admin_required():
            return
        try:
            progress = max(0, min(100, int(data.get("progress", 0))))
        except (TypeError, ValueError):
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Progress must be between 0 and 100"})
            return
        with db_connect() as db:
            result = db.execute("UPDATE enrollments SET progress=?,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?", (progress, enrollment_id))
        self.send_json(HTTPStatus.OK if result.rowcount else HTTPStatus.NOT_FOUND, {"ok": bool(result.rowcount)})

    def submit_assignment(self, assignment_id: int, data: dict) -> None:
        account = self.get_current_account("student")
        if not account:
            self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in to submit this assignment"})
            return
        response = str(data.get("response", "")).strip()
        if not response or len(response) > 20000:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Enter an assignment response under 20,000 characters"})
            return
        with db_connect() as db:
            exists = db.execute("SELECT a.id FROM assignments a JOIN courses c ON c.id=a.course_id JOIN enrollments e ON e.course_id=a.course_id AND e.account_id=? WHERE a.id=? AND c.status='published'", (account["id"], assignment_id)).fetchone()
            if not exists:
                self.send_json(HTTPStatus.NOT_FOUND, {"error": "Assignment not found for an enrolled course"})
                return
            db.execute("INSERT INTO assignment_submissions(assignment_id,account_id,response) VALUES(?,?,?) ON CONFLICT(assignment_id,account_id) DO UPDATE SET response=excluded.response,submitted_at=strftime('%Y-%m-%dT%H:%M:%fZ','now'),status='submitted',grade='',feedback=''", (assignment_id, account["id"], response))
        self.send_json(HTTPStatus.CREATED, {"ok": True})

    def submit_quiz_attempt(self, quiz_id: int, data: dict) -> None:
        account = self.get_current_account("student")
        if not account:
            self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in to submit a quiz"})
            return
        answers = data.get("answers")
        if not isinstance(answers, list) or len(answers) > 100:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Quiz answers are invalid"})
            return
        with db_connect() as db:
            quiz = db.execute("SELECT q.questions_json,l.module_id,m.course_id,c.title AS course_title FROM quizzes q JOIN lessons l ON l.id=q.lesson_id JOIN course_modules m ON m.id=l.module_id JOIN courses c ON c.id=m.course_id WHERE q.id=? AND c.status='published'", (quiz_id,)).fetchone()
            if not quiz:
                self.send_json(HTTPStatus.NOT_FOUND, {"error": "Quiz not found"})
                return
            enrollment = db.execute("SELECT id FROM enrollments WHERE account_id=? AND course_id=?", (account["id"], quiz["course_id"])).fetchone()
            if not enrollment:
                self.send_json(HTTPStatus.FORBIDDEN, {"error": "Enroll in this course before taking its quiz"})
                return
            questions = json.loads(quiz["questions_json"])
            if len(answers) != len(questions):
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Answer every quiz question"})
                return
            score = sum(1 for index, question in enumerate(questions) if isinstance(question, dict) and answers[index] == question.get("answer"))
            db.execute("INSERT INTO quiz_attempts(quiz_id,account_id,score,total,answers_json) VALUES(?,?,?,?,?)", (quiz_id, account["id"], score, len(questions), json.dumps(answers)))
            db.execute("INSERT INTO learning_activity(account_id,activity_type,detail) VALUES(?,'quiz',?)", (account["id"], f"{quiz['course_title']}: quiz score {score}/{len(questions)}"))
        self.send_json(HTTPStatus.CREATED, {"score": score, "total": len(questions)})

    def complete_lesson(self, lesson_id: int) -> None:
        account = self.get_current_account("student")
        if not account:
            self.send_json(HTTPStatus.UNAUTHORIZED, {"error": "Sign in to track lesson progress"})
            return
        with db_connect() as db:
            lesson = db.execute("SELECT m.course_id,c.title FROM lessons l JOIN course_modules m ON m.id=l.module_id JOIN courses c ON c.id=m.course_id WHERE l.id=? AND c.status='published'", (lesson_id,)).fetchone()
            if not lesson:
                self.send_json(HTTPStatus.NOT_FOUND, {"error": "Lesson not found"})
                return
            enrollment = db.execute("SELECT id FROM enrollments WHERE account_id=? AND course_id=?", (account["id"], lesson["course_id"])).fetchone()
            if not enrollment:
                self.send_json(HTTPStatus.FORBIDDEN, {"error": "Enroll in the course before tracking lesson progress"})
                return
            db.execute("INSERT INTO lesson_completions(lesson_id,account_id) VALUES(?,?) ON CONFLICT(lesson_id,account_id) DO NOTHING", (lesson_id, account["id"]))
            total = db.execute("SELECT COUNT(*) FROM lessons l JOIN course_modules m ON m.id=l.module_id WHERE m.course_id=?", (lesson["course_id"],)).fetchone()[0]
            completed = db.execute("SELECT COUNT(*) FROM lesson_completions lc JOIN lessons l ON l.id=lc.lesson_id JOIN course_modules m ON m.id=l.module_id WHERE m.course_id=? AND lc.account_id=?", (lesson["course_id"], account["id"])).fetchone()[0]
            progress = round(completed * 100 / total) if total else 0
            db.execute("UPDATE enrollments SET progress=?,updated_at=strftime('%Y-%m-%dT%H:%M:%fZ','now') WHERE id=?", (progress, enrollment["id"]))
            db.execute("INSERT INTO learning_activity(account_id,activity_type,detail) VALUES(?,'lesson',?)", (account["id"], f"{lesson['title']}: lesson completed"))
        self.send_json(HTTPStatus.OK, {"ok": True, "progress": progress, "completed": completed, "total": total})

    def review_submission(self, submission_id: int, data: dict) -> None:
        if not self.admin_required():
            return
        grade = str(data.get("grade", "")).strip()[:32]
        feedback = str(data.get("feedback", "")).strip()[:5000]
        with db_connect() as db:
            result = db.execute("UPDATE assignment_submissions SET grade=?,feedback=?,status='reviewed' WHERE id=?", (grade, feedback, submission_id))
        self.send_json(HTTPStatus.OK if result.rowcount else HTTPStatus.NOT_FOUND, {"ok": bool(result.rowcount)})

    def issue_certificate(self, data: dict) -> None:
        if not self.admin_required():
            return
        try:
            account_id = int(data.get("account_id"))
        except (ValueError, TypeError):
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Select a student"})
            return
        course_id = str(data.get("course_id", ""))
        with db_connect() as db:
            completed = db.execute("SELECT e.id FROM enrollments e JOIN accounts a ON a.id=e.account_id JOIN courses c ON c.id=e.course_id WHERE e.account_id=? AND e.course_id=? AND e.progress=100 AND a.role='student' AND c.status='published'", (account_id, course_id)).fetchone()
            if not completed:
                self.send_json(HTTPStatus.BAD_REQUEST, {"error": "The student must be enrolled and complete the course before a certificate can be issued"})
                return
            certificate_no = f"TA-{time.strftime('%Y%m%d')}-{secrets.token_hex(4).upper()}"
            try:
                db.execute("INSERT INTO certificates(account_id,course_id,certificate_no) VALUES(?,?,?)", (account_id, course_id, certificate_no))
            except sqlite3.IntegrityError:
                self.send_json(HTTPStatus.CONFLICT, {"error": "A certificate has already been issued for this student and course"})
                return
        self.send_json(HTTPStatus.CREATED, {"certificate_no": certificate_no})

    def update_module(self, module_id: int, data: dict) -> None:
        if not self.admin_required():
            return
        title = str(data.get("title", "")).strip()[:160]
        with db_connect() as db:
            result = db.execute("UPDATE course_modules SET title=? WHERE id=?", (title, module_id))
        self.send_json(HTTPStatus.OK if result.rowcount and title else HTTPStatus.NOT_FOUND, {"ok": bool(result.rowcount and title)})

    def update_lesson(self, lesson_id: int, data: dict) -> None:
        if not self.admin_required():
            return
        title = str(data.get("title", "")).strip()[:160]
        if not title:
            self.send_json(HTTPStatus.BAD_REQUEST, {"error": "Lesson title is required"})
            return
        with db_connect() as db:
            result = db.execute("UPDATE lessons SET title=?,content=?,video_url=? WHERE id=?", (title, str(data.get("content", ""))[:20000], str(data.get("video_url", ""))[:1000], lesson_id))
        self.send_json(HTTPStatus.OK if result.rowcount else HTTPStatus.NOT_FOUND, {"ok": bool(result.rowcount)})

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
