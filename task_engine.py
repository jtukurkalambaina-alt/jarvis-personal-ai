"""
JARVIS Personal AI - Task Engine

Safe foundation for creating and tracking internal tasks.
This module does not execute external actions.
"""

import sqlite3
import json
import hashlib
import secrets

from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager


BASE_DIR = Path(__file__).resolve().parent
TASK_DATABASE = BASE_DIR / "jarvis_tasks.db"
AUDIT_CHECKPOINT = BASE_DIR / "jarvis_audit_checkpoint.json"
ALLOWED_STATUSES = {
    "pending",
    "running",
    "completed",
    "failed",
    "cancelled",
    "uncertain",
}


def current_time():
    """Return the current UTC timestamp."""
    return datetime.now(timezone.utc).isoformat()


@contextmanager
def get_connection():
    """Open and safely close a task database connection."""

    connection = sqlite3.connect(
        TASK_DATABASE,
        timeout=15
    )

    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 15000")

    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_task_database():
    """Create the task database and table if they do not exist."""

    with get_connection() as connection:
        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = FULL")

        connection.execute("""
            CREATE TABLE IF NOT EXISTS tasks (
                task_id TEXT PRIMARY KEY,
                task_type TEXT NOT NULL,
                description TEXT NOT NULL,
                status TEXT NOT NULL,
                permission_level INTEGER NOT NULL,
                result_json TEXT,
                error TEXT,
                created_at TEXT NOT NULL,
                updated_at TEXT NOT NULL
            )
        """)

        connection.execute("""
            CREATE TABLE IF NOT EXISTS task_audit (
                audit_id INTEGER PRIMARY KEY AUTOINCREMENT,
                task_id TEXT NOT NULL,
                previous_status TEXT,
                new_status TEXT NOT NULL,
                reason TEXT,
                changed_at TEXT NOT NULL,
                changed_by TEXT NOT NULL
            )
        """)

        # Add hash-chain columns to existing audit tables safely.
        audit_columns = {
            row[1]
            for row in connection.execute(
                "PRAGMA table_info(task_audit)"
            ).fetchall()
        }

        if "previous_hash" not in audit_columns:
            connection.execute(
                "ALTER TABLE task_audit ADD COLUMN previous_hash TEXT"
            )

        if "record_hash" not in audit_columns:
            connection.execute(
                "ALTER TABLE task_audit ADD COLUMN record_hash TEXT"
            )



def calculate_audit_hash(record):
    """
    Calculate a SHA-256 hash for an audit record.
    Uses deterministic JSON serialization.
    """

    payload = {
        "audit_id": record["audit_id"],
        "task_id": record["task_id"],
        "previous_status": record["previous_status"],
        "new_status": record["new_status"],
        "reason": record["reason"],
        "changed_at": record["changed_at"],
        "changed_by": record["changed_by"],
        "previous_hash": record["previous_hash"],
    }

    canonical_data = json.dumps(
        payload,
        sort_keys=True,
        ensure_ascii=False,
        separators=(",", ":")
    )

    return hashlib.sha256(
        canonical_data.encode("utf-8")
    ).hexdigest()
def get_audit_chain_state():
    """
    Return the current position of the audit hash chain.
    This function does not modify audit records.
    """

    with get_connection() as connection:
        row = connection.execute("""
            SELECT
                COUNT(*) AS record_count,
                MAX(audit_id) AS latest_audit_id
            FROM task_audit
        """).fetchone()

        latest_hash = None

        if row["latest_audit_id"] is not None:
            latest_record = connection.execute("""
                SELECT record_hash
                FROM task_audit
                WHERE audit_id = ?
            """, (row["latest_audit_id"],)).fetchone()

            latest_hash = latest_record["record_hash"]

        return {
            "record_count": row["record_count"],
            "latest_audit_id": row["latest_audit_id"],
            "latest_hash": latest_hash,
        }
def save_audit_checkpoint():
    """
    Save the current audit-chain position to a separate JSON file.
    Uses a temporary file and atomic replacement.
    """

    temporary_file = AUDIT_CHECKPOINT.with_suffix(".tmp")

    try:
        state = get_audit_chain_state()

        checkpoint = {
            "record_count": state["record_count"],
            "latest_audit_id": state["latest_audit_id"],
            "latest_hash": state["latest_hash"],
            "saved_at": current_time(),
        }

        with temporary_file.open("w", encoding="utf-8") as file:
            json.dump(
                checkpoint,
                file,
                indent=4,
                ensure_ascii=False
            )
            file.flush()

        temporary_file.replace(AUDIT_CHECKPOINT)

        return True, "Audit checkpoint saved successfully."

    except (OSError, sqlite3.Error) as error:
        return False, f"Checkpoint update failed: {error}"


def verify_audit_checkpoint():
    """
    Compare the saved checkpoint with the current audit chain.
    """

    if not AUDIT_CHECKPOINT.exists():
        return False, "Audit checkpoint file is missing."

    try:
        with AUDIT_CHECKPOINT.open("r", encoding="utf-8") as file:
            checkpoint = json.load(file)

    except (OSError, json.JSONDecodeError):
        return False, "Audit checkpoint file is unreadable or invalid."

    required_fields = {
        "record_count",
        "latest_audit_id",
        "latest_hash",
        "saved_at",
    }

    if not isinstance(checkpoint, dict):
        return False, "Invalid audit checkpoint structure."

    if not required_fields.issubset(checkpoint):
        return False, "Audit checkpoint is missing required fields."

    count = checkpoint["record_count"]
    latest_id = checkpoint["latest_audit_id"]
    latest_hash = checkpoint["latest_hash"]

    if not isinstance(count, int) or isinstance(count, bool) or count < 0:
        return False, "Invalid checkpoint record count."

    if latest_id is not None and (
        not isinstance(latest_id, int) or isinstance(latest_id, bool)
    ):
        return False, "Invalid checkpoint audit ID."

    if latest_hash is not None and not isinstance(latest_hash, str):
        return False, "Invalid checkpoint hash."

    chain_valid, chain_message = verify_audit_chain()

    if not chain_valid:
        return False, chain_message

    current_state = get_audit_chain_state()

    if count != current_state["record_count"]:
        return False, "Audit checkpoint record count mismatch."

    if latest_id != current_state["latest_audit_id"]:
        return False, "Audit checkpoint latest ID mismatch."

    if latest_hash != current_state["latest_hash"]:
        return False, "Audit checkpoint hash mismatch."

    return True, "Audit checkpoint and hash chain verified successfully."
def record_task_audit(
    connection,
    task_id,
    previous_status,
    new_status,
    reason,
    changed_by="jarvis"
):
    """Record a task status event with a SHA-256 hash."""

    if not connection.in_transaction:
        raise RuntimeError(
            "Audit records must be written inside a database transaction."
        )

    previous_record = connection.execute("""
        SELECT record_hash
        FROM task_audit
        ORDER BY audit_id DESC
        LIMIT 1
    """).fetchone()

    previous_hash = (
        previous_record["record_hash"]
        if previous_record
        else None
    )

    timestamp = current_time()

    cursor = connection.execute("""
        INSERT INTO task_audit (
            task_id,
            previous_status,
            new_status,
            reason,
            changed_at,
            changed_by,
            previous_hash,
            record_hash
        )
        VALUES (?, ?, ?, ?, ?, ?, ?, NULL)
    """, (
        task_id,
        previous_status,
        new_status,
        reason,
        timestamp,
        changed_by,
        previous_hash
    ))

    record = {
        "audit_id": cursor.lastrowid,
        "task_id": task_id,
        "previous_status": previous_status,
        "new_status": new_status,
        "reason": reason,
        "changed_at": timestamp,
        "changed_by": changed_by,
        "previous_hash": previous_hash,
    }

    record_hash = calculate_audit_hash(record)

    connection.execute("""
        UPDATE task_audit
        SET record_hash = ?
        WHERE audit_id = ?
    """, (
        record_hash,
        cursor.lastrowid
    ))

def verify_audit_chain():
    """
    Verify the integrity and sequence of all task audit records.

    Returns:
        (True, message) if the complete chain is valid.
        (False, message) if an integrity problem is detected.
    """

    initialize_task_database()

    with get_connection() as connection:
        rows = connection.execute("""
            SELECT
                audit_id,
                task_id,
                previous_status,
                new_status,
                reason,
                changed_at,
                changed_by,
                previous_hash,
                record_hash
            FROM task_audit
            ORDER BY audit_id ASC
        """).fetchall()

    expected_previous_hash = None

    for row in rows:
        record = dict(row)

        if not record["record_hash"]:
            return False, (
                f"Audit record {record['audit_id']} "
                "has no stored hash."
            )

        if record["previous_hash"] != expected_previous_hash:
            return False, (
                f"Hash-chain link mismatch at audit record "
                f"{record['audit_id']}."
            )

        calculated_hash = calculate_audit_hash(record)

        if calculated_hash != record["record_hash"]:
            return False, (
                f"Hash mismatch at audit record "
                f"{record['audit_id']}."
            )

        expected_previous_hash = record["record_hash"]

    return True, (
        f"Audit chain verified successfully. "
        f"{len(rows)} record(s) checked."
    )

def get_task_audit(task_id, limit=50):
    """
    Retrieve chronological audit history for one task.
    This function only reads audit records.
    """

    if not isinstance(task_id, str) or not task_id.strip():
        return []

    if not isinstance(limit, int) or isinstance(limit, bool):
        return []

    if limit < 1 or limit > 500:
        return []

    initialize_task_database()

    with get_connection() as connection:
        rows = connection.execute("""
            SELECT
                audit_id,
                task_id,
                previous_status,
                new_status,
                reason,
                changed_at,
                changed_by,
                previous_hash,
                record_hash
            FROM task_audit
            WHERE task_id = ?
            ORDER BY audit_id DESC
            LIMIT ?
        """, (task_id, limit)).fetchall()

    return [dict(row) for row in reversed(rows)]

def create_task(
    task_type,
    description,
    permission_level=1
):
    """Create a new internal task."""

    if not isinstance(task_type, str) or not task_type.strip():
        return False, "Task type must be a non-empty string."

    if not isinstance(description, str) or not description.strip():
        return False, "Task description must be a non-empty string."

    if (
        isinstance(permission_level, bool)
        or not isinstance(permission_level, int)
        or permission_level not in (1, 2, 3)
    ):
        return False, "Permission level must be 1, 2 or 3."

    initialize_task_database()

    task_id = secrets.token_hex(8)
    timestamp = current_time()

    with get_connection() as connection:
        connection.execute("""
            INSERT INTO tasks (
                task_id,
                task_type,
                description,
                status,
                permission_level,
                created_at,
                updated_at
            )
            VALUES (?, ?, ?, ?, ?, ?, ?)
        """, (
            task_id,
            task_type.strip(),
            description.strip(),
            "pending",
            permission_level,
            timestamp,
            timestamp
        ))
        record_task_audit(
            connection,
            task_id,
            None,
            "pending",
            "Task created.",
            changed_by="jarvis"
        )

    checkpoint_ok, checkpoint_message = save_audit_checkpoint()

    return True, {
        "task_id": task_id,
        "status": "pending",
        "message": (
            "Task created successfully."
            if checkpoint_ok
            else "Task was committed, but checkpoint saving failed. "
                 "JARVIS must stop for integrity verification."
        ),
        "checkpoint_ok": checkpoint_ok,
        "checkpoint_message": checkpoint_message
    }
def get_task(task_id):
    """Retrieve one task by its ID."""

    if not isinstance(task_id, str) or not task_id.strip():
        return None

    initialize_task_database()

    with get_connection() as connection:
        row = connection.execute("""
            SELECT *
            FROM tasks
            WHERE task_id = ?
        """, (task_id,)).fetchone()

    if not row:
        return None

    return dict(row)


def update_task_status(
    task_id,
    new_status,
    result=None,
    error=None
):
    """Atomically update a task's status."""

    if not isinstance(new_status, str):
        return False, "Invalid task status."

    if new_status not in ALLOWED_STATUSES:
        return False, "Invalid task status."

    if not isinstance(task_id, str) or not task_id.strip():
        return False, "Invalid task ID."

    if new_status == "completed" and error is not None:
        return False, "A completed task cannot contain an error."

    if new_status == "failed":
        if not isinstance(error, str) or not error.strip():
            return False, "A failed task requires an error description."

    if new_status == "uncertain":
        if not isinstance(error, str) or not error.strip():
            return False, "An uncertain task requires an explanation."

    if error is not None and not isinstance(error, str):
        return False, "Error must be text."

    try:
        result_json = (
            json.dumps(result, ensure_ascii=False)
            if result is not None
            else None
        )
    except (TypeError, ValueError):
        return False, "Task result must be JSON serializable."

    initialize_task_database()

    allowed_transitions = {
        "pending": {"running", "cancelled"},
        "running": {"completed", "failed", "cancelled", "uncertain"},
        "uncertain": {"completed", "failed", "cancelled"},
        "completed": set(),
        "failed": set(),
        "cancelled": set(),
    }

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")

        row = connection.execute("""
            SELECT status, permission_level
            FROM tasks
            WHERE task_id = ?
        """, (task_id,)).fetchone()
        if not row:
            return False, "Task not found."

        old_status = row["status"]
        # Enforce permission before starting a pending task.
        if old_status == "pending" and new_status == "running":

            permission_level = row["permission_level"]

            # Level 2 and Level 3 remain blocked for now.
            if permission_level != 1:
                return False, (
                    f"Task start blocked: permission level "
                    f"{permission_level} is not currently authorized."
                )

            from permission_guard import evaluate_permission

            allowed, permission_message = evaluate_permission(
                action="update_internal_task_status",
                permission_level=permission_level
            )

            if not allowed:
                return False, (
                    "Task start blocked: " + str(permission_message)
                )

        if new_status not in allowed_transitions.get(old_status, set()):
            return False, (
                f"Cannot change task status from "
                f"{old_status} to {new_status}."
            )

        cursor = connection.execute("""
            UPDATE tasks
            SET status = ?,
                result_json = ?,
                error = ?,
                updated_at = ?
            WHERE task_id = ?
              AND status = ?
        """, (
            new_status,
            result_json,
            error,
            current_time(),
            task_id,
            old_status
        ))

        if cursor.rowcount != 1:
            return False, "Task status update failed."

        audit_reason = (
            error if error is not None
            else f"Task status changed to {new_status}."
        )

        record_task_audit(
            connection,
            task_id,
            old_status,
            new_status,
            audit_reason,
            changed_by="jarvis"
        )
    checkpoint_ok, checkpoint_message = save_audit_checkpoint()

    return True, {
        "message": (
            f"Task status updated to {new_status}."
            if checkpoint_ok
            else "Task status was committed, but checkpoint saving failed. "
                 "JARVIS must stop for integrity verification."
        ),
        "checkpoint_ok": checkpoint_ok,
        "checkpoint_message": checkpoint_message
    }


def list_tasks(limit=50):
    """Return the most recently updated tasks."""

    if (
        isinstance(limit, bool)
        or not isinstance(limit, int)
        or not 1 <= limit <= 500
    ):
        return []

    initialize_task_database()

    with get_connection() as connection:
        rows = connection.execute("""
            SELECT *
            FROM tasks
            ORDER BY updated_at DESC
            LIMIT ?
        """, (limit,)).fetchall()

    return [dict(row) for row in rows]
def recover_interrupted_tasks():
    """
    Mark tasks left running after a previous JARVIS process stopped.

    This function does not execute or retry any task.
    """

    initialize_task_database()

    recovery_message = (
        "Marked uncertain during startup recovery. "
        "The previous execution outcome must be verified manually."
    )

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")

        interrupted_tasks = connection.execute("""
            SELECT task_id, error
            FROM tasks
            WHERE status = 'running'
        """).fetchall()

        for task in interrupted_tasks:
            task_id = task["task_id"]
            previous_error = task["error"]

            combined_error = (
                recovery_message
                if not previous_error
                else previous_error + " | " + recovery_message
            )

            cursor = connection.execute("""
                UPDATE tasks
                SET status = 'uncertain',
                    error = ?,
                    updated_at = ?
                WHERE task_id = ?
                  AND status = 'running'
            """, (
                combined_error,
                current_time(),
                task_id
            ))

            if cursor.rowcount != 1:
                raise RuntimeError(
                    f"Recovery failed for task {task_id}."
                )
            record_task_audit(
                connection,
                task_id,
                "running",
                "uncertain",
                recovery_message,
                changed_by="jarvis"
            )
        recovered_count = len(interrupted_tasks)

    if recovered_count > 0:
        checkpoint_ok, checkpoint_message = save_audit_checkpoint()

        if not checkpoint_ok:
            return False, (
                f"Recovery was committed: {recovered_count} interrupted "
                f"task(s) marked uncertain. However, checkpoint saving "
                f"failed: {checkpoint_message} JARVIS must stop for "
                f"integrity verification. Do not retry recovery blindly."
            )

    return True, (
        f"Recovery completed. "
        f"{recovered_count} interrupted task(s) marked uncertain."
    )


def cancel_task(task_id):
    """
    Safely cancel a task that has not started.

    Running and uncertain tasks require separate handling.
    This function does not stop external operations.
    """

    if not isinstance(task_id, str) or not task_id.strip():
        return False, "Invalid task ID."

    initialize_task_database()

    with get_connection() as connection:
        connection.execute("BEGIN IMMEDIATE")

        row = connection.execute("""
            SELECT status
            FROM tasks
            WHERE task_id = ?
        """, (task_id,)).fetchone()

        if not row:
            return False, "Task not found."

        if row["status"] != "pending":
            return False, (
                f"Cannot safely cancel a task with status "
                f"{row['status']}. Only pending tasks can be cancelled."
            )

        cursor = connection.execute("""
            UPDATE tasks
            SET status = 'cancelled',
                error = NULL,
                updated_at = ?
            WHERE task_id = ?
              AND status = 'pending'
        """, (
            current_time(),
            task_id
        ))

        if cursor.rowcount != 1:
            return False, "Task cancellation failed."

        record_task_audit(
            connection,
            task_id,
            "pending",
            "cancelled",
            "Pending task cancelled.",
            changed_by="jarvis"
        )

    checkpoint_ok, checkpoint_message = save_audit_checkpoint()

    if not checkpoint_ok:
        return False, (
            "Task cancellation was committed, but checkpoint saving "
            f"failed: {checkpoint_message} "
            "JARVIS must stop for integrity verification. "
            "Do not retry cancellation blindly."
        )

    return True, "Pending task cancelled successfully."
