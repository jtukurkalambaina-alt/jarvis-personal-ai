import tempfile
from pathlib import Path
from datetime import datetime, timezone, timedelta
import approval_database as db

with tempfile.TemporaryDirectory() as temp_dir:
    db.DATABASE_FILE = Path(temp_dir) / "test_approvals.db"
    db.initialize_database()

    def make_record(request_id):
        return {
            "request_id": request_id,
            "status": "pending",
            "executed": False,
            "action": "test_action",
            "details": "Duplicate Gmail message test",
            "code_hash": "c" * 64,
            "processed_message_ids": [],
            "expires_at": (
                datetime.now(timezone.utc)
                + timedelta(minutes=10)
            ).isoformat()
        }

    db.create_approval_record(make_record("TEST-A"))
    db.create_approval_record(make_record("TEST-B"))

    first = db.transition_approval(
        "TEST-A", "approved", "shared-message-001"
    )

    second = db.transition_approval(
        "TEST-B", "approved", "shared-message-001"
    )

    print("FIRST APPROVAL:", first)
    print("DUPLICATE MESSAGE ATTEMPT:", second)

    with db.get_connection() as connection:
        rows = connection.execute("""
            SELECT request_id, status, executed
            FROM approvals
            ORDER BY request_id
        """).fetchall()

        count = connection.execute("""
            SELECT COUNT(*)
            FROM processed_gmail_messages
        """).fetchone()[0]

    print("FINAL RECORDS:", [dict(row) for row in rows])
    print("PROCESSED MESSAGE COUNT:", count)
    print("TEMPORARY DATABASE ONLY: YES")
