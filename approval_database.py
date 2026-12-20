
import sqlite3
import json

from pathlib import Path
from datetime import datetime, timezone
from contextlib import contextmanager


BASE_DIR = Path(__file__).resolve().parent

DATABASE_FILE = BASE_DIR / "jarvis_approvals.db"
JSON_FILE = BASE_DIR / "pending_approvals.json"


@contextmanager
def get_connection():
    """Open and safely close a SQLite connection."""

    connection = sqlite3.connect(
        DATABASE_FILE,
        timeout=15
    )

    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA busy_timeout = 15000")

    try:
        with connection:
            yield connection
    finally:
        connection.close()


def initialize_database():
    """Create the approval database and table."""

    with get_connection() as connection:

        connection.execute("PRAGMA journal_mode = WAL")
        connection.execute("PRAGMA synchronous = FULL")

        connection.execute("""
            CREATE TABLE IF NOT EXISTS approvals (
                request_id TEXT PRIMARY KEY,
                record_json TEXT NOT NULL,
                status TEXT NOT NULL,
                executed INTEGER NOT NULL DEFAULT 0,
                gmail_thread_id TEXT,
                gmail_message_id TEXT,
                created_at TEXT,
                expires_at TEXT
            )
        """)
        connection.execute("""
            CREATE TABLE IF NOT EXISTS processed_gmail_messages (
                message_id TEXT PRIMARY KEY,
                request_id TEXT NOT NULL,
                processed_at TEXT NOT NULL
            )
        """)

def migrate_json_approvals():
    """Copy existing JSON approval records into SQLite safely."""

    if not JSON_FILE.exists():
        print("No JSON approval file found.")
        return

    with open(JSON_FILE, "r", encoding="utf-8") as file:
        approvals = json.load(file)

    if not isinstance(approvals, dict):
        raise ValueError("Invalid approval JSON structure.")

    imported = 0
    skipped = 0

    with get_connection() as connection:

        for request_id, record in approvals.items():

            if not isinstance(record, dict):
                raise ValueError(
                    f"Invalid approval record: {request_id}"
                )

            if record.get("request_id") != request_id:
                raise ValueError(
                    f"Request ID mismatch: {request_id}"
                )

            cursor = connection.execute("""
                INSERT OR IGNORE INTO approvals (
                    request_id,
                    record_json,
                    status,
                    executed,
                    gmail_thread_id,
                    gmail_message_id,
                    created_at,
                    expires_at
                )
                VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """, (
                request_id,
                json.dumps(record, ensure_ascii=False),
                record.get("status", "pending"),
                int(bool(record.get("executed", False))),
                record.get("gmail_thread_id"),
                record.get("gmail_message_id"),
                record.get("created_at"),
                record.get("expires_at")
            ))

            if cursor.rowcount == 1:
                imported += 1
            else:
                skipped += 1

    print("Migration completed.")
    print("Imported:", imported)
    print("Already present:", skipped)



def load_approvals():
    """Load approval records and verify JSON/SQLite consistency."""

    initialize_database()

    approvals = {}

    with get_connection() as connection:

        rows = connection.execute("""
            SELECT
                request_id,
                record_json,
                status,
                executed,
                gmail_thread_id,
                gmail_message_id,
                created_at,
                expires_at
            FROM approvals
        """).fetchall()

        for row in rows:

            request_id = row["request_id"]

            try:
                record = json.loads(row["record_json"])
            except (json.JSONDecodeError, TypeError):
                raise ValueError(
                    f"Invalid JSON in approval record: {request_id}"
                )

            if not isinstance(record, dict):
                raise ValueError(
                    f"Invalid database record: {request_id}"
                )

            if record.get("request_id") != request_id:
                raise ValueError(
                    f"Database request ID mismatch: {request_id}"
                )

            if record.get("status") != row["status"]:
                raise ValueError(
                    f"Approval status mismatch: {request_id}"
                )

            if record.get("executed") is not bool(row["executed"]):
                raise ValueError(
                    f"Approval execution status mismatch: {request_id}"
                )

            if record.get("gmail_thread_id") != row["gmail_thread_id"]:
                raise ValueError(
                    f"Gmail thread ID mismatch: {request_id}"
                )

            if record.get("gmail_message_id") != row["gmail_message_id"]:
                raise ValueError(
                    f"Gmail message ID mismatch: {request_id}"
                )

            if record.get("created_at") != row["created_at"]:
                raise ValueError(
                    f"Approval creation timestamp mismatch: {request_id}"
                )

            if record.get("expires_at") != row["expires_at"]:
                raise ValueError(
                    f"Approval expiration timestamp mismatch: {request_id}"
                )

            approvals[request_id] = record

    return approvals




def save_approvals(approvals):
    """Save approval records without overwriting existing records."""

    if not isinstance(approvals, dict):
        raise ValueError("Approvals must be a dictionary.")

    initialize_database()

    try:
        with get_connection() as connection:
            connection.execute("BEGIN IMMEDIATE")

            for request_id, record in approvals.items():

                if not isinstance(request_id, str) or not request_id.strip():
                    raise ValueError("Invalid approval request ID.")

                if not isinstance(record, dict):
                    raise ValueError(
                        f"Invalid approval record: {request_id}"
                    )

                if record.get("request_id") != request_id:
                    raise ValueError(
                        f"Approval request ID mismatch: {request_id}"
                    )

                connection.execute("""
                    INSERT INTO approvals (
                        request_id,
                        record_json,
                        status,
                        executed,
                        gmail_thread_id,
                        gmail_message_id,
                        created_at,
                        expires_at
                    )
                    VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                """, (
                    request_id,
                    json.dumps(record, ensure_ascii=False),
                    record.get("status", "pending"),
                    int(record.get("executed") is True),
                    record.get("gmail_thread_id"),
                    record.get("gmail_message_id"),
                    record.get("created_at"),
                    record.get("expires_at")
                ))

    except sqlite3.IntegrityError as error:
        raise ValueError(
            "An approval record already exists. Existing records were not overwritten."
        ) from error


def create_approval_record(record):
    """Create a new approval record without overwriting existing records."""

    if not isinstance(record, dict):
        return False, "Invalid approval record."

    request_id = record.get("request_id")

    if not isinstance(request_id, str) or not request_id.strip():
        return False, "Invalid or missing request ID."

    if record.get("status") != "pending":
        return False, "New approval must have pending status."

    if record.get("executed") is not False:
        return False, "New approval must not be executed."

    if (
        not isinstance(record.get("action"), str)
        or not record["action"].strip()
    ):
        return False, "Invalid approval action."

    if (
        not isinstance(record.get("details"), str)
        or not record["details"].strip()
    ):
        return False, "Invalid approval details."

    code_hash = record.get("code_hash")

    if (
        not isinstance(code_hash, str)
        or len(code_hash) != 64
        or any(char not in "0123456789abcdef" for char in code_hash)
    ):
        return False, "Invalid approval code hash."

    processed_ids = record.get("processed_message_ids")

    if (
        not isinstance(processed_ids, list)
        or any(
            not isinstance(item, str) or not item
            for item in processed_ids
        )
        or len(processed_ids) != len(set(processed_ids))
    ):
        return False, "Invalid processed message ID list."

    try:
        record_json = json.dumps(record, ensure_ascii=False)

        initialize_database()

        with get_connection() as connection:
            connection.execute("BEGIN IMMEDIATE")

            connection.execute("""
                INSERT INTO approvals (
                    request_id,
                    record_json,
                    status,
                    executed,
                    gmail_thread_id,
                    gmail_message_id,
                    created_at,
                    expires_at
                )
                VALUES (?, ?, ?, 0, ?, ?, ?, ?)
            """, (
                request_id,
                record_json,
                "pending",
                record.get("gmail_thread_id"),
                record.get("gmail_message_id"),
                record.get("created_at"),
                record.get("expires_at")
            ))

        return True, "Approval record created."

    except sqlite3.IntegrityError:
        return False, "Approval request ID already exists."

    except (sqlite3.Error, TypeError, ValueError) as error:
        return False, f"Approval database error: {error}"


def update_gmail_message_metadata(
    request_id,
    message_id,
    thread_id
):
    """Save Gmail message and thread IDs safely."""

    if any(
        not isinstance(value, str) or not value.strip()
        for value in (request_id, message_id, thread_id)
    ):
        return False, "Invalid or missing Gmail metadata."

    initialize_database()

    try:
        with get_connection() as connection:
            connection.execute("BEGIN IMMEDIATE")

            row = connection.execute("""
                SELECT record_json, status
                FROM approvals
                WHERE request_id = ?
            """, (request_id,)).fetchone()

            if not row:
                return False, "Approval request not found."

            if row["status"] != "pending":
                return False, "Approval request is no longer pending."

            record = json.loads(row["record_json"])

            if not isinstance(record, dict):
                return False, "Invalid approval database record."

            if record.get("request_id") != request_id:
                return False, "Approval request ID mismatch."

            if record.get("status") != row["status"]:
                return False, "Approval status mismatch."

            record["gmail_message_id"] = message_id
            record["gmail_thread_id"] = thread_id

            cursor = connection.execute("""
                UPDATE approvals
                SET record_json = ?,
                    gmail_message_id = ?,
                    gmail_thread_id = ?
                WHERE request_id = ?
                  AND status = 'pending'
            """, (
                json.dumps(record, ensure_ascii=False),
                message_id,
                thread_id,
                request_id
            ))

            if cursor.rowcount != 1:
                connection.rollback()
                return False, "Gmail metadata could not be saved."

        return True, "Gmail metadata saved."

    except (sqlite3.Error, ValueError, TypeError) as error:
        return False, f"Gmail metadata database error: {error}"


def transition_approval(
    request_id,
    new_status,
    message_id=None
):
    """Atomically approve or reject a pending request.

    Records the decision only. Does not execute the requested action.
    """

    allowed_statuses = {"approved", "rejected"}

    if (
        not isinstance(request_id, str)
        or not request_id.strip()
    ):
        return False, "Invalid approval request ID."

    if new_status not in allowed_statuses:
        return False, "Invalid approval status."

    if message_id is not None and (
        not isinstance(message_id, str) or not message_id.strip()
    ):
        return False, "Invalid Gmail message ID."

    initialize_database()

    try:
        with get_connection() as connection:
            connection.execute("BEGIN IMMEDIATE")

            row = connection.execute("""
                SELECT record_json, status, executed
                FROM approvals
                WHERE request_id = ?
            """, (request_id,)).fetchone()

            if not row:
                return False, "Approval request not found."

            record = json.loads(row["record_json"])

            if not isinstance(record, dict):
                return False, "Invalid approval database record."

            if record.get("request_id") != request_id:
                return False, "Approval request ID mismatch."

            if record.get("status") != row["status"]:
                return False, "Approval status mismatch."

            if record.get("executed") is not bool(row["executed"]):
                return False, "Approval execution status mismatch."

            if row["status"] != "pending":
                return False, "Approval request is no longer pending."

            if row["executed"] != 0:
                return False, "Approval request has already been executed."

            expires_at = record.get("expires_at")

            if not isinstance(expires_at, str) or not expires_at.strip():
                return False, "Approval expiry time is missing."

            try:
                expiry = datetime.fromisoformat(
                    expires_at.replace("Z", "+00:00")
                )

                if expiry.tzinfo is None or expiry.utcoffset() is None:
                    return False, "Approval expiry must include a timezone."

            except ValueError:
                return False, "Invalid approval expiry time."

            now = datetime.now(timezone.utc)

            if now >= expiry:
                record["status"] = "expired"

                cursor = connection.execute("""
                    UPDATE approvals
                    SET record_json = ?,
                        status = 'expired'
                    WHERE request_id = ?
                      AND status = 'pending'
                      AND executed = 0
                """, (
                    json.dumps(record, ensure_ascii=False),
                    request_id
                ))

                if cursor.rowcount != 1:
                    connection.rollback()
                    return False, "Could not safely expire approval."

                return False, "Approval request has expired."

            processed_ids = record.get("processed_message_ids", [])

            if (
                not isinstance(processed_ids, list)
                or any(
                    not isinstance(item, str) or not item
                    for item in processed_ids
                )
                or len(processed_ids) != len(set(processed_ids))
            ):
                return False, "Invalid processed Gmail message list."

            if message_id and message_id in processed_ids:
                return False, "This email has already been processed."

            record["processed_message_ids"] = processed_ids
            record["status"] = new_status
            record["decision_at"] = now.isoformat()

            cursor = connection.execute("""
                UPDATE approvals
                SET record_json = ?,
                    status = ?
                WHERE request_id = ?
                  AND status = 'pending'
                  AND executed = 0
            """, (
                json.dumps(record, ensure_ascii=False),
                new_status,
                request_id
            ))

            if cursor.rowcount != 1:
                connection.rollback()
                return False, "Approval status could not be updated."

            if message_id:
                connection.execute("""
                    INSERT INTO processed_gmail_messages (
                        message_id,
                        request_id,
                        processed_at
                    )
                    VALUES (?, ?, ?)
                """, (
                    message_id,
                    request_id,
                    now.isoformat()
                ))

        return True, f"Request successfully {new_status}."

    except sqlite3.IntegrityError:
        return False, "This Gmail message ID has already been processed."

    except (sqlite3.Error, ValueError, TypeError) as error:
        return False, f"Approval database error: {error}"


def mark_as_executed(request_id):
    """
    Record completion after a separately claimed action succeeds.

    This function does not execute the action.
    """

    initialize_database()

    with get_connection() as connection:

        connection.execute("BEGIN IMMEDIATE")

        row = connection.execute("""
            SELECT record_json, status, executed
            FROM approvals
            WHERE request_id = ?
        """, (request_id,)).fetchone()

        if not row:
            return False, "Approval request not found."

        if row["status"] != "executing":
            return False, (
                "Request must be claimed before it can be marked executed."
            )
        if row["executed"] != 0:
            return False, "Request has already been executed."

        try:
            record = json.loads(row["record_json"])
        except (json.JSONDecodeError, TypeError):
            return False, "Invalid approval record."

        if not isinstance(record, dict):
            return False, "Invalid approval record."

        if record.get("request_id") != request_id:
            return False, "Approval request ID mismatch."

        # Verify database and JSON record status agree.
        if record.get("status") != "executing":
            return False, "Approval record status mismatch."

        # Ensure the request has not already been executed.
        if record.get("executed") is not False:
            return False, "Approval record execution state is invalid."

        record["executed"] = True
        record["status"] = "executed"
        record["executed_at"] = datetime.now(
            timezone.utc
        ).isoformat()

        cursor = connection.execute("""
            UPDATE approvals
            SET record_json = ?,
                status = 'executed',
                executed = 1
            WHERE request_id = ?
              AND status = 'executing'
              AND executed = 0
        """, (
            json.dumps(record, ensure_ascii=False),
            request_id
        ))

        if cursor.rowcount != 1:
            return False, "Execution status could not be updated."

    return True, "Execution recorded successfully."


def claim_approval(
    request_id,
    expected_action,
    expected_details
):
    """
    Atomically claim an approved request.

    Verifies the original action, details, and expiration
    before changing approved -> executing.

    This function does not execute the requested action.
    """

    if not isinstance(request_id, str) or not request_id.strip():
        return False, "Invalid request ID."

    if (
        not isinstance(expected_action, str)
        or not expected_action.strip()
    ):
        return False, "Invalid expected action."

    if (
        not isinstance(expected_details, str)
        or not expected_details.strip()
    ):
        return False, "Invalid expected details."

    initialize_database()

    with get_connection() as connection:

        connection.execute("BEGIN IMMEDIATE")

        row = connection.execute("""
            SELECT record_json, status, executed
            FROM approvals
            WHERE request_id = ?
        """, (request_id,)).fetchone()

        if not row:
            return False, "Approval request not found."

        if row["status"] != "approved":
            return False, "Only approved requests can be claimed."

        if row["executed"] != 0:
            return False, "Request has already been executed."

        try:
            record = json.loads(row["record_json"])
        except (json.JSONDecodeError, TypeError):
            return False, "Invalid approval record."

        if not isinstance(record, dict):
            return False, "Invalid approval record."

        if record.get("request_id") != request_id:
            return False, "Approval request ID mismatch."

        if record.get("status") != "approved":
            return False, "Approval record status mismatch."

        if record.get("executed") is not False:
            return False, "Approval record execution state is invalid."

        if record.get("action") != expected_action:
            return False, "Approved action does not match."

        if record.get("details") != expected_details:
            return False, "Approved details do not match."

        expires_at = record.get("expires_at")

        if not isinstance(expires_at, str):
            return False, "Missing approval expiration time."

        try:
            expiry = datetime.fromisoformat(
                expires_at.replace("Z", "+00:00")
            )

            if expiry.tzinfo is None or expiry.utcoffset() is None:
                return False, (
                    "Approval expiration must include a timezone."
                )

        except ValueError:
            return False, "Invalid approval expiration time."

        now = datetime.now(timezone.utc)

        if now >= expiry:
            return False, "Approval request has expired."

        claimed_at = now.isoformat()

        record["status"] = "executing"
        record["claimed_at"] = claimed_at

        cursor = connection.execute("""
            UPDATE approvals
            SET record_json = ?,
                status = 'executing'
            WHERE request_id = ?
              AND status = 'approved'
              AND executed = 0
        """, (
            json.dumps(record, ensure_ascii=False),
            request_id
        ))

        if cursor.rowcount != 1:
            return False, "Approval could not be claimed."

    return True, {
        "request_id": request_id,
        "action": record["action"],
        "details": record["details"],
        "status": "executing",
        "claimed_at": claimed_at,
        "message": "Approval successfully claimed. No action was executed."
    }


if __name__ == "__main__":

    initialize_database()

    migrate_json_approvals()

    print("JARVIS approval database ready.")
    print("Database:", DATABASE_FILE)
