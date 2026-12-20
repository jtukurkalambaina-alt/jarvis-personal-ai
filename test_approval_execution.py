
import tempfile
import json
import sqlite3
from pathlib import Path
from datetime import datetime, timezone, timedelta

import approval_database as db


# Use an isolated temporary database.
temp_dir = tempfile.TemporaryDirectory()
db.DATABASE_FILE = Path(temp_dir.name) / "test_approvals.db"

print("TEMPORARY DATABASE:", db.DATABASE_FILE)

db.initialize_database()

request_id = "TEST-EXECUTION-001"
action = "send_test_email"
details = "Send a test email to the approved recipient."

record = {
    "request_id": request_id,
    "status": "pending",
    "executed": False,
    "action": action,
    "details": details,
    "code_hash": "a" * 64,
    "processed_message_ids": [],
    "created_at": datetime.now(timezone.utc).isoformat(),
    "expires_at": (
        datetime.now(timezone.utc) + timedelta(minutes=10)
    ).isoformat()
}

print("\n1. CREATE APPROVAL")
print(db.create_approval_record(record))

print("\n2. APPROVE REQUEST")
print(db.transition_approval(request_id, "approved"))

print("\n3. CLAIM WITH WRONG ACTION")
print(
    db.claim_approval(
        request_id,
        "wrong_action",
        details
    )
)

print("\n4. CLAIM WITH CORRECT ACTION")
print(
    db.claim_approval(
        request_id,
        action,
        details
    )
)

print("\n5. RECORD EXECUTION")
print(db.mark_as_executed(request_id))

print("\n6. ATTEMPT DUPLICATE EXECUTION")
print(db.mark_as_executed(request_id))

print("\n7. VERIFY FINAL DATABASE STATE")

connection = sqlite3.connect(db.DATABASE_FILE)

try:
    row = connection.execute("""
        SELECT status, executed, record_json
        FROM approvals
        WHERE request_id = ?
    """, (request_id,)).fetchone()

    print("DATABASE STATUS:", row[0])
    print("EXECUTED FLAG:", row[1])

    final_record = json.loads(row[2])
    print("JSON STATUS:", final_record["status"])
    print("JSON EXECUTED:", final_record["executed"])

finally:
    connection.close()
print("\nREAL DATABASE TOUCHED: NO")
print("TEST DATABASE ONLY: YES")

temp_dir.cleanup()
