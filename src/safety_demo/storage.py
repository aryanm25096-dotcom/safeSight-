"""SQLite incident logging and annotated snapshot persistence."""

from __future__ import annotations

import csv
import io
import sqlite3
import threading
from datetime import datetime
from pathlib import Path

import cv2
import numpy as np

from safety_demo.tracker import IncidentEvent

_MIGRATION_COLUMNS: tuple[tuple[str, str], ...] = (
    ("status", "TEXT NOT NULL DEFAULT 'Open'"),
    ("zone", "TEXT NOT NULL DEFAULT 'Assembly Floor'"),
    ("assigned_to", "TEXT NOT NULL DEFAULT 'Safety Officer'"),
    ("notes", "TEXT NOT NULL DEFAULT ''"),
    ("acknowledged_at", "TEXT"),
    ("resolved_at", "TEXT"),
    ("duration_seconds", "REAL NOT NULL DEFAULT 0.0"),
)


class IncidentStore:
    """Thread-safe SQLite store and snapshot writer for safety incidents."""

    def __init__(self, db_path: Path, snapshots_dir: Path) -> None:
        self.db_path = db_path
        self.snapshots_dir = snapshots_dir
        self._lock = threading.Lock()

        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        self._init_db()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, check_same_thread=False)
        conn.execute("PRAGMA journal_mode=WAL;")
        return conn

    def _init_db(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute(
                """
                CREATE TABLE IF NOT EXISTS incidents (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    timestamp TEXT NOT NULL,
                    camera_id TEXT NOT NULL,
                    type TEXT NOT NULL,
                    confidence REAL NOT NULL,
                    snapshot_path TEXT NOT NULL,
                    status TEXT NOT NULL DEFAULT 'Open',
                    zone TEXT NOT NULL DEFAULT 'Assembly Floor',
                    assigned_to TEXT NOT NULL DEFAULT 'Safety Officer',
                    notes TEXT NOT NULL DEFAULT '',
                    acknowledged_at TEXT,
                    resolved_at TEXT,
                    duration_seconds REAL NOT NULL DEFAULT 0.0
                )
                """
            )
            existing = {
                row[1] for row in conn.execute("PRAGMA table_info(incidents)").fetchall()
            }
            for col_name, col_def in _MIGRATION_COLUMNS:
                if col_name not in existing:
                    conn.execute(f"ALTER TABLE incidents ADD COLUMN {col_name} {col_def}")
            conn.commit()

    def save_incident(self, event: IncidentEvent, annotated_frame: np.ndarray) -> tuple[int, Path]:
        """Save annotated snapshot to disk and insert row into SQLite."""
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S_%f")[:21]
        tid = f"_id{event.track_id}" if event.track_id is not None else ""
        filename = f"{stamp}_{event.incident_type.lower()}{tid}.jpg"
        snap_path = self.snapshots_dir / filename
        cv2.imwrite(str(snap_path), annotated_frame)

        with self._lock, self._connect() as conn:
            cur = conn.execute(
                """
                INSERT INTO incidents (
                    timestamp, camera_id, type, confidence, snapshot_path,
                    status, zone, duration_seconds
                )
                VALUES (?, ?, ?, ?, ?, 'Open', ?, ?)
                """,
                (
                    event.timestamp,
                    event.camera_id,
                    event.incident_type,
                    float(event.confidence),
                    str(snap_path),
                    event.zone,
                    float(event.duration_seconds),
                ),
            )
            conn.commit()
            row_id = int(cur.lastrowid or 0)
        return row_id, snap_path

    def list_incidents(
        self,
        limit: int = 50,
        status: str | None = None,
        incident_type: str | None = None,
        search: str | None = None,
    ) -> list[dict]:
        clauses: list[str] = []
        params: list[object] = []
        if status and status != "All":
            clauses.append("status = ?")
            params.append(status)
        if incident_type and incident_type != "All":
            clauses.append("type = ?")
            params.append(incident_type)
        if search:
            q = f"%{search.strip()}%"
            clauses.append("(CAST(id AS TEXT) LIKE ? OR camera_id LIKE ? OR zone LIKE ? OR type LIKE ?)")
            params.extend([q, q, q, q])

        where_sql = f"WHERE {' AND '.join(clauses)}" if clauses else ""
        params.append(limit)
        with self._lock, self._connect() as conn:
            conn.row_factory = sqlite3.Row
            rows = conn.execute(
                f"SELECT id, timestamp, camera_id, type, confidence, snapshot_path, "
                f"status, zone, assigned_to, notes, acknowledged_at, resolved_at, duration_seconds "
                f"FROM incidents {where_sql} ORDER BY id DESC LIMIT ?",
                params,
            ).fetchall()
            return [dict(r) for r in rows]

    def get_incident(self, incident_id: int) -> dict | None:
        with self._lock, self._connect() as conn:
            conn.row_factory = sqlite3.Row
            row = conn.execute(
                "SELECT id, timestamp, camera_id, type, confidence, snapshot_path, "
                "status, zone, assigned_to, notes, acknowledged_at, resolved_at, duration_seconds "
                "FROM incidents WHERE id = ?",
                (incident_id,),
            ).fetchone()
            return dict(row) if row else None

    def update_incident_status(self, incident_id: int, status: str) -> dict | None:
        now_iso = datetime.now().strftime("%Y-%m-%d %H:%M:%S")
        with self._lock, self._connect() as conn:
            if status == "Acknowledged":
                conn.execute(
                    "UPDATE incidents SET status = ?, acknowledged_at = COALESCE(acknowledged_at, ?) WHERE id = ?",
                    (status, now_iso, incident_id),
                )
            elif status in {"Resolved", "False Alarm"}:
                conn.execute(
                    "UPDATE incidents SET status = ?, acknowledged_at = COALESCE(acknowledged_at, ?), resolved_at = ? WHERE id = ?",
                    (status, now_iso, now_iso, incident_id),
                )
            else:
                conn.execute(
                    "UPDATE incidents SET status = ? WHERE id = ?",
                    (status, incident_id),
                )
            conn.commit()
        return self.get_incident(incident_id)

    def update_incident_note(
        self,
        incident_id: int,
        assigned_to: str | None = None,
        notes: str | None = None,
    ) -> dict | None:
        with self._lock, self._connect() as conn:
            if assigned_to is not None and notes is not None:
                conn.execute(
                    "UPDATE incidents SET assigned_to = ?, notes = ? WHERE id = ?",
                    (assigned_to, notes, incident_id),
                )
            elif assigned_to is not None:
                conn.execute(
                    "UPDATE incidents SET assigned_to = ? WHERE id = ?",
                    (assigned_to, incident_id),
                )
            elif notes is not None:
                conn.execute(
                    "UPDATE incidents SET notes = ? WHERE id = ?",
                    (notes, incident_id),
                )
            conn.commit()
        return self.get_incident(incident_id)

    def counts_by_type(self) -> dict[str, int]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT type, COUNT(*) FROM incidents GROUP BY type"
            ).fetchall()
            return {str(r[0]): int(r[1]) for r in rows}

    def counts_by_status(self) -> dict[str, int]:
        with self._lock, self._connect() as conn:
            rows = conn.execute(
                "SELECT status, COUNT(*) FROM incidents GROUP BY status"
            ).fetchall()
            return {str(r[0]): int(r[1]) for r in rows}

    def analytics_summary(self) -> dict:
        by_type = self.counts_by_type()
        by_status = self.counts_by_status()
        with self._lock, self._connect() as conn:
            zone_rows = conn.execute(
                "SELECT zone, COUNT(*) FROM incidents GROUP BY zone ORDER BY COUNT(*) DESC"
            ).fetchall()
            hour_rows = conn.execute(
                "SELECT substr(timestamp, 12, 2) AS hr, COUNT(*) FROM incidents GROUP BY hr"
            ).fetchall()
        hours = {f"{h:02d}": 0 for h in range(24)}
        for hr, cnt in hour_rows:
            if hr in hours:
                hours[hr] = int(cnt)
        return {
            "total": sum(by_type.values()),
            "by_type": by_type,
            "by_status": by_status,
            "by_zone": {str(r[0]): int(r[1]) for r in zone_rows},
            "by_hour": hours,
        }

    def export_csv(self) -> str:
        rows = self.list_incidents(limit=1000)
        buf = io.StringIO()
        writer = csv.writer(buf)
        writer.writerow(
            [
                "id",
                "timestamp",
                "camera_id",
                "zone",
                "type",
                "confidence",
                "status",
                "assigned_to",
                "acknowledged_at",
                "resolved_at",
                "duration_seconds",
                "notes",
                "snapshot_path",
            ]
        )
        for r in rows:
            writer.writerow(
                [
                    r["id"],
                    r["timestamp"],
                    r["camera_id"],
                    r["zone"],
                    r["type"],
                    r["confidence"],
                    r["status"],
                    r["assigned_to"],
                    r["acknowledged_at"] or "",
                    r["resolved_at"] or "",
                    r["duration_seconds"],
                    r["notes"],
                    r["snapshot_path"],
                ]
            )
        return buf.getvalue()

    def clear_incidents(self) -> None:
        with self._lock, self._connect() as conn:
            conn.execute("DELETE FROM incidents")
            conn.commit()
