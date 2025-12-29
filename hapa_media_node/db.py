from __future__ import annotations

import json
import sqlite3
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable, Optional


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


def open_conn(db_path: Path) -> sqlite3.Connection:
    conn = sqlite3.connect(str(db_path))
    conn.row_factory = sqlite3.Row
    return conn


def init_db(db_path: Path) -> None:
    db_path.parent.mkdir(parents=True, exist_ok=True)

    with open_conn(db_path) as conn:
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS tasks (
              task_id TEXT PRIMARY KEY,
              type TEXT NOT NULL,
              status TEXT NOT NULL,
              stage TEXT NOT NULL,
              progress REAL NOT NULL,
              error TEXT,
              request_json TEXT NOT NULL,
              result_asset_id TEXT,
              created_at TEXT NOT NULL,
              updated_at TEXT NOT NULL,
              started_at TEXT,
              finished_at TEXT
            )
            """
        )
        conn.execute(
            """
            CREATE TABLE IF NOT EXISTS assets (
              asset_id TEXT PRIMARY KEY,
              type TEXT NOT NULL,
              path TEXT NOT NULL,
              metadata_json TEXT NOT NULL,
              created_at TEXT NOT NULL
            )
            """
        )
        conn.commit()


def create_task(
    db_path: Path,
    *,
    task_id: str,
    task_type: str,
    request: dict[str, Any],
) -> None:
    now = utc_now_iso()
    with open_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO tasks (
              task_id, type, status, stage, progress, error, request_json,
              result_asset_id, created_at, updated_at, started_at, finished_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                task_id,
                task_type,
                "queued",
                "queued",
                0.0,
                None,
                json.dumps(request),
                None,
                now,
                now,
                None,
                None,
            ),
        )
        conn.commit()


def list_task_ids_by_status(db_path: Path, statuses: Iterable[str]) -> list[str]:
    statuses_list = list(statuses)
    if not statuses_list:
        return []

    placeholders = ",".join(["?"] * len(statuses_list))

    with open_conn(db_path) as conn:
        rows = conn.execute(
            f"SELECT task_id FROM tasks WHERE status IN ({placeholders}) ORDER BY created_at ASC",
            tuple(statuses_list),
        ).fetchall()
        return [row["task_id"] for row in rows]


def get_task(db_path: Path, task_id: str) -> Optional[dict[str, Any]]:
    with open_conn(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM tasks WHERE task_id = ?",
            (task_id,),
        ).fetchone()
        if not row:
            return None

        result = dict(row)
        result["request"] = json.loads(result.pop("request_json"))
        return result


def set_task_fields(db_path: Path, task_id: str, fields: dict[str, Any]) -> None:
    if not fields:
        return

    fields = dict(fields)
    fields["updated_at"] = utc_now_iso()

    keys = list(fields.keys())
    set_clause = ", ".join([f"{k} = ?" for k in keys])
    values = [fields[k] for k in keys]

    with open_conn(db_path) as conn:
        conn.execute(
            f"UPDATE tasks SET {set_clause} WHERE task_id = ?",
            (*values, task_id),
        )
        conn.commit()


def claim_task_for_run(db_path: Path, task_id: str) -> bool:
    now = utc_now_iso()
    with open_conn(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE tasks
            SET status = ?, stage = ?, progress = ?, updated_at = ?, started_at = ?
            WHERE task_id = ? AND status = ?
            """,
            ("running", "starting", 0.05, now, now, task_id, "queued"),
        )
        conn.commit()
        return cur.rowcount == 1


def mark_running_tasks_as_queued(db_path: Path) -> int:
    now = utc_now_iso()
    with open_conn(db_path) as conn:
        cur = conn.execute(
            """
            UPDATE tasks
            SET status = ?, stage = ?, updated_at = ?
            WHERE status = ?
            """,
            ("queued", "queued_after_restart", now, "running"),
        )
        conn.commit()
        return cur.rowcount


def create_asset(
    db_path: Path,
    *,
    asset_id: str,
    asset_type: str,
    path: str,
    metadata: dict[str, Any],
) -> None:
    now = utc_now_iso()

    with open_conn(db_path) as conn:
        conn.execute(
            """
            INSERT INTO assets (asset_id, type, path, metadata_json, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (
                asset_id,
                asset_type,
                path,
                json.dumps(metadata),
                now,
            ),
        )
        conn.commit()


def get_asset(db_path: Path, asset_id: str) -> Optional[dict[str, Any]]:
    with open_conn(db_path) as conn:
        row = conn.execute(
            "SELECT * FROM assets WHERE asset_id = ?",
            (asset_id,),
        ).fetchone()
        if not row:
            return None

        result = dict(row)
        result["metadata"] = json.loads(result.pop("metadata_json"))
        return result
