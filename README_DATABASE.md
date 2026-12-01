# TestAtlas database and API

The site uses a small Python standard-library server and SQLite database. It stores account records, hashed passwords, sessions, course enrollments and progress, learning activity, recent lesson selections, and contact messages. The database file is created automatically on first start.

## Run locally

In PowerShell, from the project folder:

```powershell
$env:ADMIN_EMAIL = "admin@example.com"
$env:ADMIN_PASSWORD = "use-a-long-random-password"
python server.py
```

Open `http://localhost:8000`. The server creates `data/testatlas.sqlite3`. The admin console is at `/admin/`.

To preserve data on a server host, set `TESTATLAS_DB_PATH` to a path on that host's persistent disk. Uploaded lesson materials are stored in an `uploads` directory beside the database by default; set `TESTATLAS_UPLOAD_DIR` if they need a separate persistent path. Do not put the database file or uploads in the Git repository.

## Hosting

GitHub Pages cannot run the Python API. Host the full site and `server.py` together on a Python-capable service, with a persistent disk mounted for the SQLite file. Set `ADMIN_EMAIL`, `ADMIN_PASSWORD`, `PORT` (provided by most hosts), and `TESTATLAS_DB_PATH` in the host's environment settings. The app serves the website and API on the same origin, which keeps session cookies same-origin.

Do not use an ephemeral filesystem for the SQLite path: its contents can be lost when the host restarts or redeploys. Back up the database file and its SQLite WAL files using the host's supported backup process.

## Data and security

- Student passwords are hashed with scrypt; plaintext passwords are never stored.
- Admin records and contact messages require an admin session.
- Admin credentials are bootstrapped from environment variables on startup. Never put production credentials in `.env.example`, HTML, JavaScript, or Git.
- The admin console is served at `/admin/`; configure a long, unique admin password before exposing the site publicly.
- Existing browser-only demo records cannot be securely migrated because earlier versions did not retain password credentials. Students must create database-backed accounts; contact messages submitted before this API was running are not in the database.

The server uses only Python's standard library and SQLite, so no `pip install` step is required.

## Admin course management

The admin console can create, edit, publish, or unpublish courses; organize modules and lessons; attach PDF, DOC/DOCX, PPT/PPTX, and MP4/WEBM/MOV materials (up to 100 MB per file); and create lesson quizzes and course assignments. Admins can enroll students, update progress, review and grade assignment submissions, issue completion certificates, and view course performance reports. Students access published course lessons, quizzes, assignments, and issued certificates through the course pages and dashboard.

## Container deployment

Build with `docker build -t testatlas .` and run with a persistent volume mounted at `/data`. Provide `ADMIN_EMAIL` and `ADMIN_PASSWORD` as server secrets. Use one application instance for this SQLite setup; horizontal scaling needs a shared database such as PostgreSQL instead.
