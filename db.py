import sqlite3
from contextlib import contextmanager
from datetime import datetime
from pathlib import Path

DB_PATH = Path(__file__).parent / "jobs.db"

SCHEMA = """
CREATE TABLE IF NOT EXISTS jobs (
    id          INTEGER PRIMARY KEY AUTOINCREMENT,
    linkedin_id TEXT    UNIQUE,
    title       TEXT    NOT NULL,
    company     TEXT,
    location    TEXT,
    workplace   TEXT,   -- Remote / Hybrid / On-site
    employment  TEXT,   -- Full-time / Part-time / Contract
    description TEXT,
    url         TEXT,
    salary      TEXT,
    posted_at   TEXT,
    scraped_at  TEXT    NOT NULL,
    applied     INTEGER DEFAULT 0,
    starred     INTEGER DEFAULT 0,
    notes       TEXT
);

CREATE INDEX IF NOT EXISTS idx_title   ON jobs(title);
CREATE INDEX IF NOT EXISTS idx_company ON jobs(company);
CREATE INDEX IF NOT EXISTS idx_applied ON jobs(applied);
CREATE INDEX IF NOT EXISTS idx_starred ON jobs(starred);
"""


@contextmanager
def connection():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    con.execute("PRAGMA journal_mode=WAL")
    try:
        yield con
        con.commit()
    finally:
        con.close()


def init():
    with connection() as con:
        con.executescript(SCHEMA)


def upsert_job(job: dict) -> bool:
    """Insert or update a job. Returns True if it was new."""
    now = datetime.utcnow().isoformat()
    sql = """
        INSERT INTO jobs (linkedin_id, title, company, location, workplace,
                          employment, description, url, salary, posted_at, scraped_at)
        VALUES (:linkedin_id, :title, :company, :location, :workplace,
                :employment, :description, :url, :salary, :posted_at, :scraped_at)
        ON CONFLICT(linkedin_id) DO UPDATE SET
            title       = excluded.title,
            company     = excluded.company,
            location    = excluded.location,
            workplace   = excluded.workplace,
            employment  = excluded.employment,
            description = excluded.description,
            salary      = excluded.salary,
            posted_at   = excluded.posted_at,
            scraped_at  = excluded.scraped_at
    """
    job.setdefault("scraped_at", now)
    with connection() as con:
        cur = con.execute(sql, job)
        return cur.rowcount > 0


def search_jobs(query: str = "", company: str = "", location: str = "",
                starred_only: bool = False, hide_applied: bool = False,
                limit: int = 50) -> list[sqlite3.Row]:
    clauses = ["1=1"]
    params: list = []

    if query:
        clauses.append("(title LIKE ? OR description LIKE ? OR company LIKE ?)")
        q = f"%{query}%"
        params += [q, q, q]
    if company:
        clauses.append("company LIKE ?")
        params.append(f"%{company}%")
    if location:
        clauses.append("location LIKE ?")
        params.append(f"%{location}%")
    if starred_only:
        clauses.append("starred = 1")
    if hide_applied:
        clauses.append("applied = 0")

    sql = f"""
        SELECT * FROM jobs
        WHERE {' AND '.join(clauses)}
        ORDER BY scraped_at DESC
        LIMIT ?
    """
    params.append(limit)
    with connection() as con:
        return con.execute(sql, params).fetchall()


def get_job(job_id: int) -> sqlite3.Row | None:
    with connection() as con:
        return con.execute("SELECT * FROM jobs WHERE id = ?", (job_id,)).fetchone()


def mark_applied(job_id: int):
    with connection() as con:
        con.execute("UPDATE jobs SET applied = 1 WHERE id = ?", (job_id,))


def mark_starred(job_id: int, starred: bool = True):
    with connection() as con:
        con.execute("UPDATE jobs SET starred = ? WHERE id = ?", (int(starred), job_id))


def add_note(job_id: int, note: str):
    with connection() as con:
        con.execute("UPDATE jobs SET notes = ? WHERE id = ?", (note, job_id))


def stats() -> dict:
    with connection() as con:
        total     = con.execute("SELECT COUNT(*) FROM jobs").fetchone()[0]
        applied   = con.execute("SELECT COUNT(*) FROM jobs WHERE applied=1").fetchone()[0]
        starred   = con.execute("SELECT COUNT(*) FROM jobs WHERE starred=1").fetchone()[0]
        companies = con.execute("SELECT COUNT(DISTINCT company) FROM jobs").fetchone()[0]
        top_cos   = con.execute(
            "SELECT company, COUNT(*) c FROM jobs GROUP BY company ORDER BY c DESC LIMIT 5"
        ).fetchall()
        return {
            "total": total,
            "applied": applied,
            "starred": starred,
            "companies": companies,
            "top_companies": [(r["company"], r["c"]) for r in top_cos],
        }
