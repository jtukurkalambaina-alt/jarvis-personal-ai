import tempfile
from pathlib import Path
from datetime import datetime, timezone, timedelta
import approval_database as db

with tempfile.TemporaryDirectory() as temp_dir:
    db.DATABASE_FILE = Path(temp_dir) / "test_approvals.db"

    expiry = (
        datetime.now(timezone.utc) + timedelta(minutes=10)
    ).isoformat()

    record = {
        "request_id": "TEST-APPROVAL-001",
        "status": "pending",
        "executed": False,
        "action": "test_internal_action",
        "details": "Temporary database safety test",
        "code_hash": "a" * 64,
        "processed_message_ids": [],
        "expires_at": expiry,
        "created_at": datetime.now(timezone.utc).isoformat()
    }

    first = db.create_approval_record(record)
    duplicate = db.create_approval_record(record)

    print("FIRST CREATION:", first)
    print("DUPLICATE CREATION:", duplicate)

    with db.get_connection() as connection:
        count = connection.execute(
            "SELECT COUNT(*) FROM approvals"
        ).fetchone()[0]

    print("RECORD COUNT:", count)
    print("TEST DATABASE ONLY: YES")
