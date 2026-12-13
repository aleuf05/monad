"""Single-worker persistent Sketchwright job API."""
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
import os
from pathlib import Path
import re
import resource
import shutil
import sqlite3
import threading
import time
import traceback
from uuid import uuid4

from foundry.captain import Captain, CodexFailure, JobCancelled
from foundry.presentation import develop, dump

STATE = Path(os.getenv("SKETCHWRIGHT_STATE", "/var/lib/sketchwright"))
PUBLIC = STATE / "public"
ORIGIN = os.getenv("SKETCHWRIGHT_ORIGIN", "https://cameronlampley.com")
PORT = int(os.getenv("SKETCHWRIGHT_PORT", "4786"))
ID = re.compile(r"[a-f0-9]{32}")
EXERCISE = re.compile(r"SW-[0-9]{3,}")
WAKE = threading.Event()


class RequestError(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


@contextmanager
def database():
    conn = sqlite3.connect(STATE / "jobs.sqlite", timeout=8)
    conn.execute("PRAGMA foreign_keys=ON")
    conn.row_factory = sqlite3.Row
    try:
        with conn:
            yield conn
    finally:
        conn.close()


def add_event(conn, job, message, stage=None):
    timestamp = time.time()
    conn.execute("INSERT INTO events(job, timestamp, message) VALUES (?, ?, ?)", (job, timestamp, message))
    if stage:
        conn.execute("UPDATE jobs SET stage = ? WHERE id = ?", (stage, job))


def event(job, message, stage=None):
    with database() as conn:
        add_event(conn, job, message, stage)


def catalog():
    entries = []
    for path in PUBLIC.iterdir():
        if path.is_dir() and EXERCISE.fullmatch(path.name):
            spec = json.loads((path / "exercise.json").read_text())
            entries.append({key: spec[key] for key in ("id", "title", "difficulty", "intent")})
    return sorted(entries, key=lambda item: int(item["id"].split("-")[1]))


def write_catalog():
    private = STATE / "catalog.tmp"
    dump(private, catalog())
    os.replace(private, PUBLIC / "catalog.json")


def initialize():
    for directory in (PUBLIC, STATE / "turns", STATE / "staging"):
        directory.mkdir(exist_ok=True, mode=0o755 if directory == PUBLIC else 0o700)
    with database() as conn:
        conn.executescript("""
        PRAGMA journal_mode=WAL;
        CREATE TABLE IF NOT EXISTS jobs(
            id TEXT PRIMARY KEY, kind TEXT NOT NULL, status TEXT NOT NULL,
            stage TEXT NOT NULL, created REAL NOT NULL, started REAL, ended REAL,
            brief TEXT NOT NULL DEFAULT '', difficulty TEXT NOT NULL, batch TEXT REFERENCES jobs(id),
            candidate INTEGER, result TEXT, exercise TEXT, error TEXT, metrics TEXT,
            cancel INTEGER NOT NULL DEFAULT 0
        );
        CREATE TABLE IF NOT EXISTS events(
            id INTEGER PRIMARY KEY, job TEXT NOT NULL REFERENCES jobs(id),
            timestamp REAL NOT NULL, message TEXT NOT NULL
        );
        CREATE INDEX IF NOT EXISTS events_by_job ON events(job, id);
        CREATE UNIQUE INDEX IF NOT EXISTS one_active_job ON jobs((1)) WHERE status IN ('queued','running');
        """)
        for row in conn.execute("SELECT * FROM jobs WHERE status='running'"):
            index = row["exercise"]
            if index and (PUBLIC / index / "verification.json").is_file():
                status, message = "completed", "Recovered atomically published exercise after service restart."
            elif row["cancel"]:
                status, message = "cancelled", "Cancellation recovered after service restart."
            else:
                status, message = "failed", "The service restarted during this job. The saved input can be retried."
            conn.execute("UPDATE jobs SET status=?, ended=?, stage=?, error=? WHERE id=?",
                         (status, time.time(), status.title(), message if status == "failed" else None, row["id"]))
            add_event(conn, row["id"], message)
    for path in STATE.glob("jobs.sqlite*"):
        path.chmod(0o600)
    for parent in (STATE / "staging", STATE / "turns"):
        for path in parent.iterdir():
            if path.is_dir():
                shutil.rmtree(path)
    write_catalog()


def begin(kind, body):
    if not isinstance(body, dict):
        raise RequestError(400, "Expected a JSON object.")
    identifier, now = uuid4().hex, time.time()
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT 1 FROM jobs WHERE status IN ('queued','running')").fetchone():
            raise RequestError(409, "The Foundry already has an active job. Try again once it finishes.")
        if conn.execute("SELECT count(*) FROM jobs WHERE created>?", (now - 3600,)).fetchone()[0] >= 12:
            raise RequestError(429, "The Foundry reached its hourly job limit.")
        if conn.execute("SELECT count(*) FROM jobs WHERE created>?", (now - 86400,)).fetchone()[0] >= 30:
            raise RequestError(429, "The Foundry reached its daily job limit.")
        if shutil.disk_usage(STATE).free < 250 * 1024**2 or (STATE / "jobs.sqlite").stat().st_size > 250 * 1024**2:
            raise RequestError(503, "The Foundry's storage limit has been reached.")
        batch, index = None, None
        brief = ""
        if kind == "batch":
            if set(body) != {"brief", "difficulty"}:
                raise RequestError(400, "A design brief and difficulty are required.")
            brief, difficulty = body["brief"], body["difficulty"]
            if not isinstance(brief, str) or len(brief) > 640 or difficulty not in ("Easy", "Intermediate", "Advanced"):
                raise RequestError(400, "Choose a difficulty and enter up to 640 brief characters.")
            brief = brief.strip()
        else:
            if set(body) != {"batch", "candidate"}:
                raise RequestError(400, "A saved batch and candidate are required.")
            batch, index = body["batch"], body["candidate"]
            if not isinstance(batch, str) or not ID.fullmatch(batch) or type(index) is not int or not 1 <= index <= 16:
                raise RequestError(400, "Candidate number must be between 1 and 16.")
            parent = conn.execute("SELECT * FROM jobs WHERE id=? AND kind='batch' AND status='completed'", (batch,)).fetchone()
            if parent is None:
                raise RequestError(404, "That completed batch is unavailable.")
            previous = conn.execute("SELECT id FROM jobs WHERE batch=? AND candidate=? AND status='completed'",
                                    (batch, index)).fetchone()
            if previous:
                return previous["id"]
            difficulty = parent["difficulty"]
        conn.execute("""INSERT INTO jobs(id,kind,status,stage,created,brief,difficulty,batch,candidate)
                        VALUES (?,?,'queued','Queued',?,?,?,?,?)""",
                     (identifier, kind, now, brief, difficulty, batch, index))
        add_event(conn, identifier, "Job saved and queued.")
    WAKE.set()
    return identifier


def get_job(identifier, since):
    with database() as conn:
        row = conn.execute("SELECT * FROM jobs WHERE id=?", (identifier,)).fetchone()
        if row is None:
            raise RequestError(404, "Job unavailable.")
        result = {k: row[k] for k in
                  ("id", "kind", "status", "stage", "created", "started", "ended", "brief", "difficulty", "batch",
                   "candidate", "exercise", "error")}
        result["metrics"] = json.loads(row["metrics"]) if row["metrics"] else None
        result["events"] = [dict(event_row) for event_row in conn.execute(
            "SELECT id,timestamp,message FROM events WHERE job=? AND id>? ORDER BY id", (identifier, since))]
        if row["kind"] == "batch" and row["status"] == "completed":
            if since == 0:
                result["candidates"] = json.loads(row["result"])
            result["developments"] = [dict(job) for job in conn.execute(
                """SELECT id, candidate, status, exercise FROM jobs WHERE batch=? AND kind='develop'
                   AND status='completed' ORDER BY candidate""", (identifier,))]
        return result


def cancel(identifier):
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        job = conn.execute("SELECT status,cancel FROM jobs WHERE id=?", (identifier,)).fetchone()
        if not job:
            raise RequestError(404, "Job unavailable.")
        if job["status"] == "queued":
            conn.execute("UPDATE jobs SET cancel=1,status='cancelled',stage='Cancelled',ended=? WHERE id=?",
                         (time.time(), identifier))
            add_event(conn, identifier, "Cancelled before the worker started.")
        elif job["status"] == "running" and not job["cancel"]:
            conn.execute("UPDATE jobs SET cancel=1 WHERE id=?", (identifier,))
            add_event(conn, identifier, "Cancellation requested.")
    return identifier


def check_cancel(identifier):
    with database() as conn:
        return bool(conn.execute("SELECT cancel FROM jobs WHERE id=?", (identifier,)).fetchone()[0])


def complete_batch(job, candidates, metrics):
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT cancel FROM jobs WHERE id=?", (job,)).fetchone()[0]:
            raise JobCancelled()
        conn.execute("""UPDATE jobs SET status='completed', stage='Gallery ready', result=?, metrics=?, ended=?
                        WHERE id=?""", (json.dumps(candidates), json.dumps(metrics), time.time(), job))
        add_event(conn, job, "Sixteen verified preview profiles saved.")


def next_exercise(job):
    with database() as conn:
        number = max((int(entry["id"][3:]) for entry in catalog()), default=1) + 1
        index = f"SW-{number:03}"
        conn.execute("UPDATE jobs SET exercise=? WHERE id=?", (index, job))
        return index


def publish(job, exercise, staging, metrics):
    with database() as conn:
        conn.execute("BEGIN IMMEDIATE")
        if conn.execute("SELECT cancel FROM jobs WHERE id=?", (job,)).fetchone()[0]:
            raise JobCancelled()
        os.rename(staging, PUBLIC / exercise)
        write_catalog()
        conn.execute("""UPDATE jobs SET status='completed', stage='Published', metrics=?, ended=?
                        WHERE id=?""", (json.dumps(metrics), time.time(), job))
        add_event(conn, job, f"{exercise} added to the exercise library.")


def run(job, captain):
    identifier = job["id"]
    staging = STATE / "staging" / identifier
    started = time.monotonic()
    before = resource.getrusage(resource.RUSAGE_CHILDREN)

    def log(message):
        event(identifier, message)

    def cancelled():
        return check_cancel(identifier)

    last_stage = None

    def progress(stage):
        nonlocal last_stage
        if cancelled():
            raise JobCancelled()
        if stage != last_stage:
            event(identifier, stage, stage)
            last_stage = stage

    def metrics(codex):
        after = resource.getrusage(resource.RUSAGE_CHILDREN)
        return {"seconds": round(time.monotonic() - started, 3), "codex": codex,
                "codex_cpu_seconds": round(after.ru_utime + after.ru_stime - before.ru_utime - before.ru_stime, 4),
                "child_peak_rss_kib_since_restart": after.ru_maxrss}

    try:
        if job["kind"] == "batch":
            progress("Generating candidates")
            candidates, runs = captain.candidates(job["brief"], job["difficulty"], log, cancelled)
            complete_batch(identifier, candidates, metrics(runs))
        else:
            with database() as conn:
                batch = conn.execute("SELECT result FROM jobs WHERE id=?", (job["batch"],)).fetchone()
            candidate = json.loads(batch["result"])[job["candidate"] - 1]
            candidate.pop("preview")
            progress("Geometry development")
            lesson, runs = captain.lesson(candidate, job["difficulty"], log, cancelled)
            exercise = next_exercise(identifier)
            develop(candidate, job["difficulty"], lesson, exercise, staging, progress)
            progress("Publication")
            publish(identifier, exercise, staging, metrics(runs))
    except JobCancelled:
        with database() as conn:
            conn.execute("UPDATE jobs SET status='cancelled', stage='Cancelled', ended=?, exercise=NULL WHERE id=?",
                         (time.time(), identifier))
            add_event(conn, identifier, "Job cancelled. Saved designs remain available.")
    except Exception as error:
        print(f"{identifier}: {type(error).__name__}: {error}", flush=True)
        message = str(error) if isinstance(error, CodexFailure) else "Engineering verification failed. The candidate can be retried."
        with database() as conn:
            index = conn.execute("SELECT exercise FROM jobs WHERE id=?", (identifier,)).fetchone()[0]
            if index and (PUBLIC / index / "verification.json").is_file():
                # The directory rename is the durable commit point. Restore the index on restart if needed.
                write_catalog()
                conn.execute("UPDATE jobs SET status='completed',stage='Published',ended=? WHERE id=?",
                             (time.time(), identifier))
                add_event(conn, identifier, f"Recovered publication of {index}.")
            else:
                conn.execute("UPDATE jobs SET status='failed', stage='Failed', ended=?, error=?, exercise=NULL WHERE id=?",
                             (time.time(), message, identifier))
                add_event(conn, identifier, message)
    finally:
        if staging.exists():
            shutil.rmtree(staging)


def worker():
    captain = Captain(STATE)
    while True:
        with database() as conn:
            conn.execute("BEGIN IMMEDIATE")
            job = conn.execute("SELECT * FROM jobs WHERE status='queued'").fetchone()
            if job:
                conn.execute("UPDATE jobs SET status='running', started=? WHERE id=?", (time.time(), job["id"]))
        if job:
            run(job, captain)
        else:
            WAKE.wait(.6)
            WAKE.clear()


def supervise_worker():
    try:
        worker()
    except Exception:
        traceback.print_exc()
        os._exit(1)  # systemd restarts the service and reconciles the interrupted job


class Server(ThreadingHTTPServer):
    request_queue_size = 24
    slots = threading.BoundedSemaphore(12)

    def process_request(self, request, address):
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, address)
        except Exception:
            self.slots.release()
            raise

    def process_request_thread(self, request, address):
        try:
            super().process_request_thread(request, address)
        finally:
            self.slots.release()


class Handler(BaseHTTPRequestHandler):
    server_version = "Sketchwright"
    sys_version = ""

    def setup(self):
        self.request.settimeout(5)
        super().setup()

    def log_message(self, format, *args):
        pass  # Capability URLs stay out of access logs.

    def respond(self, status, data):
        payload = json.dumps(data, ensure_ascii=False, allow_nan=False).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(payload)))
        self.end_headers()
        self.wfile.write(payload)

    def do_GET(self):
        try:
            if self.path == "/health":
                self.respond(200, {"status": "ok"})
                return
            match = re.fullmatch(r"/jobs/([a-f0-9]{32})(?:\?since=([0-9]{1,12}))?", self.path)
            if not match:
                raise RequestError(404, "Unknown endpoint.")
            self.respond(200, get_job(match[1], int(match[2] or "0")))
        except RequestError as error:
            self.respond(error.status, {"error": error.message})

    def do_POST(self):
        try:
            if self.headers.get("Origin") != ORIGIN or self.headers.get_content_type() != "application/json":
                raise RequestError(403, "Open the Sketchwright Foundry to submit a job.")
            size = self.headers.get("Content-Length", "")
            if not size.isascii() or not size.isdigit() or not 0 < int(size) <= 4096:
                raise RequestError(413, "Request exceeds the Foundry limit.")
            data = json.loads(self.rfile.read(int(size)))
            match = re.fullmatch(r"/jobs/([a-f0-9]{32})/cancel", self.path)
            if self.path in ("/batch", "/develop"):
                job = begin(self.path[1:], data)
            elif match and data == {}:
                job = cancel(match[1])
            else:
                raise RequestError(404, "Unknown endpoint.")
            self.respond(202, {"job": job})
        except (ValueError, UnicodeError):
            self.respond(400, {"error": "Invalid JSON request."})
        except RequestError as error:
            self.respond(error.status, {"error": error.message})


if __name__ == "__main__":
    # The service manager owns process lifetime. Binding first prevents a
    # second instance from recovering or consuming jobs on the same host.
    server = Server(("127.0.0.1", PORT), Handler)
    initialize()
    threading.Thread(target=supervise_worker, daemon=True, name="foundry-worker").start()
    server.serve_forever()
