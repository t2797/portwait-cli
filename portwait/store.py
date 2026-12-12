"""SQLite persistence for port wait history."""
from __future__ import annotations

import sqlite3
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

SCHEMA = """
CREATE TABLE IF NOT EXISTS attempts (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    target TEXT NOT NULL,
    started_at TEXT NOT NULL,
    finished_at TEXT,
    probes INTEGER NOT NULL DEFAULT 0,
    outcome TEXT NOT NULL DEFAULT 'pending',
    detail TEXT
);
"""

OUTCOMES = {"open", "timeout", "error"}


@dataclass(frozen=True)
class Row:
    """One recorded attempt, mirroring the attempts table."""

    id: int
    target: str
    started_at: str
    finished_at: str | None
    probes: int
    outcome: str
    detail: str | None


def utcnow() -> str:
    """Second-resolution UTC timestamp used for every row."""
    return datetime.now(timezone.utc).replace(microsecond=0).isoformat()


class History:
    """Thin wrapper over a sqlite3 connection holding probe attempts."""

    def __init__(self, path: str | Path) -> None:
        self.path = str(path)
        self.conn = sqlite3.connect(self.path)
        self.conn.row_factory = sqlite3.Row
        self.conn.executescript(SCHEMA)
        self.conn.commit()

    def close(self) -> None:
        self.conn.close()

    def __enter__(self) -> "History":
        return self

    def __exit__(self, *exc_info: object) -> None:
        self.close()

    def start(self, target: str) -> int:
        """Insert a pending row and return its identifier."""
        cur = self.conn.execute(
            "INSERT INTO attempts (target, started_at) VALUES (?, ?)",
            (target, utcnow()),
        )
        self.conn.commit()
        return int(cur.lastrowid)

    def finish(self, attempt_id: int, probes: int, outcome: str, detail: str | None = None) -> None:
        """Close out a pending row with the final probe count and verdict."""
        if outcome not in OUTCOMES:
            raise ValueError(f"unexpected outcome: {outcome}")
        self.conn.execute(
            "UPDATE attempts SET finished_at = ?, probes = ?, outcome = ?, detail = ? WHERE id = ?",
            (utcnow(), probes, outcome, detail, attempt_id),
        )
        self.conn.commit()

    def recent(self, limit: int = 10) -> list[Row]:
        """Newest attempts first, capped at limit rows."""
        if limit <= 0:
            raise ValueError("limit must be positive")
        rows = self.conn.execute(
            "SELECT id, target, started_at, finished_at, probes, outcome, detail "
            "FROM attempts ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [Row(**dict(row)) for row in rows]

    def summary(self) -> dict[str, int]:
        """Count rows per outcome, ready to feed a CSV export."""
        counts: dict[str, int] = {}
        for outcome, total in self.conn.execute(
            "SELECT outcome, COUNT(*) FROM attempts GROUP BY outcome"
        ):
            counts[str(outcome)] = int(total)
        return counts
