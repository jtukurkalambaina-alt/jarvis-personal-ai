
import tempfile
from pathlib import Path
from datetime import datetime, timezone, timedelta

import approval_database as db


# Use a temporary database only.
temp_dir = tempfile.TemporaryDirectory()
db.DATABASE_FILE = Path(temp_dir.name) / "test_expired.db"

db.initialize_database()

request_id = "TEST-EXPIRED-001"

record = {
    "request_id": request_id,
    "status": "pending",
    "executed": False,
    "action": "send_test_email",
    "details": "Send a test email to the approved recipient.",
    "code_hash": "b" * 64,
    "processed_message_ids": [],
    "created_at": datetime.now(timezone.utc).isoformat(),

    # Expired five minutes ago.
    "expires_at": (
        datetime.now(timezone.utc) - timedelta(minutes=5)
    ).isoformat()
}

print("1. CREATE EXPIRED APPROVAL")
print(db.create_approval_record(record))

print("\n2. APPROVE EXPIRED REQUEST")
print(db.transition_approval(request_id, "approved"))

print("\n3. ATTEMPT TO CLAIM EXPIRED APPROVAL")
print(
    db.claim_approval(
        request_id,
        "send_test_email",
        "Send a test email to the approved recipient."
    )
)

print("\n4. VERIFY FINAL DATABASE STATE")

import sqlite3

connection = sqlite3.connect(db.DATABASE_FILE)

try:
    row = connection.execute("""
        SELECT status, executed
        FROM approvals
        WHERE request_id = ?
    """, (request_id,)).fetchone()

    print("DATABASE STATUS:", row[0])
    print("EXECUTED FLAG:", row[1])

finally:
    connection.close()

print("\nREAL DATABASE TOUCHED: NO")
print("TEST DATABASE ONLY: YES")

temp_dir.cleanup()
