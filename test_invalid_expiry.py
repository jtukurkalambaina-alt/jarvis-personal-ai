
import tempfile
import sqlite3
import json
from pathlib import Path
from datetime import datetime, timezone, timedelta

import approval_database as db


temp_dir = tempfile.TemporaryDirectory()
db.DATABASE_FILE = Path(temp_dir.name) / "test_invalid_expiry.db"

db.initialize_database()


def create_approved_record(request_id, expiry_value):
    record = {
        "request_id": request_id,
        "status": "pending",
        "executed": False,
        "action": "send_test_email",
        "details": "Send a test email to the approved recipient.",
        "code_hash": "c" * 64,
        "processed_message_ids": [],
        "created_at": datetime.now(timezone.utc).isoformat(),
        "expires_at": expiry_value
    }

    created = db.create_approval_record(record)
    print("CREATE:", created)

    approved = db.transition_approval(request_id, "approved")
    print("APPROVE:", approved)


print("TEST 1: MALFORMED EXPIRY")

create_approved_record(
    "TEST-BAD-EXPIRY",
    "not-a-valid-date"
)

print("CLAIM RESULT:")
print(
    db.claim_approval(
        "TEST-BAD-EXPIRY",
        "send_test_email",
        "Send a test email to the approved recipient."
    )
)

print("\nTEST 2: EXPIRY WITHOUT TIMEZONE")

create_approved_record(
    "TEST-NAIVE-EXPIRY",
    (
        datetime.now(timezone.utc) + timedelta(minutes=10)
    ).replace(tzinfo=None).isoformat()
)

print("CLAIM RESULT:")
print(
    db.claim_approval(
        "TEST-NAIVE-EXPIRY",
        "send_test_email",
        "Send a test email to the approved recipient."
    )
)

print("\nVERIFY DATABASE STATES")

connection = sqlite3.connect(db.DATABASE_FILE)

try:
    rows = connection.execute("""
        SELECT request_id, status, executed
        FROM approvals
        ORDER BY request_id
    """).fetchall()

    for row in rows:
        print(row)

finally:
    connection.close()

print("\nREAL DATABASE TOUCHED: NO")
print("TEST DATABASE ONLY: YES")

temp_dir.cleanup()
