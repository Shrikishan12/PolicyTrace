"""Local audit history. Only pass reports produced by build_report."""
from contextlib import closing, contextmanager
import json
from pathlib import Path
import sqlite3


DATABASE = Path(__file__).resolve().parents[1] / "data" / "audits.sqlite3"


@contextmanager
def connection():
    DATABASE.parent.mkdir(exist_ok=True, parents=True)
    with closing(sqlite3.connect(DATABASE)) as db, db:
        db.execute("""CREATE TABLE IF NOT EXISTS audits (
            id INTEGER PRIMARY KEY, created TEXT, title TEXT, report TEXT)""")
        yield db


def save(report):
    with connection() as db:
        return db.execute("INSERT INTO audits(created,title,report) VALUES (?,?,?)",
                          (report["created"], report["demo"] or report["target"],
                           json.dumps(report))).lastrowid


def recent():
    with connection() as db:
        db.row_factory = sqlite3.Row
        return [dict(row) for row in db.execute(
            "SELECT id,created,title FROM audits ORDER BY id DESC LIMIT 50")]


def read(audit_id):
    with connection() as db:
        row = db.execute("SELECT report FROM audits WHERE id=?", (audit_id,)).fetchone()
        return json.loads(row[0]) if row else None


def save_explanation(audit_id, explanation):
    """Keep the original observations and classifications intact."""
    with connection() as db:
        db.execute("UPDATE audits SET report=json_set(report, '$.explanation', json(?)) WHERE id=?",
                   (json.dumps(explanation), audit_id))
