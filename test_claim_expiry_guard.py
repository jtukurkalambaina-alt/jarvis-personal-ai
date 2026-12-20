
import tempfile
import sqlite3
import json

from pathlib import Path
from datetime import datetime, timezone, timedelta

import approval_database as db


# Isolated temporary database.
temp_dir = tempfile.TemporaryDirectory()
db.DATABASE_FILE = Path(temp_dir.name) / "test_claim_expiry.db"

db.initialize_database()

request_id = "TEST-CLAIM-EXPIRY-001"
action = "send_test_email"
details = "Send a test email to the approved recipient."

record = {
    "request_id": request_id,
    "status": "pending",
    "executed": False,
    "action": action,
    "details": details,
    "code_hash": "d" * 64,
    "processed_message_ids": [],
    "created_at": datetime.now(timezone.utc).isoformat(),
    "expires_at": (
        datetime.now(timezone.utc) + timedelta(minutes=10)
    ).isoformat()
}

print("1. CREATE APPROVAL")
print(db.create_approval_record(record))

print("\n2. APPROVE REQUEST")
print(db.transition_approval(request_id, "approved"))

# Deliberately make the expiry timestamp past-dated,
# while leaving the database status as approved.
connection = sqlite3.connect(db.DATABASE_FILE)

try:
    row = connection.execute("""
        SELECT record_json
        FROM approvals
        WHERE request_id = ?
    """, (request_id,)).fetchone()

    stored_record = json.loads(row[0])

    stored_record["expires_at"] = (
        datetime.now(timezone.utc) - timedelta(minutes=5)
    ).isoformat()

    connection.execute("""
        UPDATE approvals
        SET record_json = ?
        WHERE request_id = ?
    """, (
        json.dumps(stored_record, ensure_ascii=False),
        request_id
    ))

    connection.commit()

finally:
    connection.close()

print("\n3. VERIFY STATUS IS STILL APPROVED")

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

print("\n4. ATTEMPT TO CLAIM EXPIRED APPROVAL")

print(
    db.claim_approval(
        request_id,
        action,
        details
    )
)

print("\n5. VERIFY FINAL DATABASE STATE")

connection = sqlite3.connect(db.DATABASE_FILE)

try:
    row = connection.execute("""
        SELECT status, executed
        FROM approvals
        WHERE request_id = ?
    """, (request_id,)).fetchone()

    print("FINAL STATUS:", row[0])
    print("FINAL EXECUTED FLAG:", row[1])

finally:
    connection.close()

print("\nREAL DATABASE TOUCHED: NO")
print("TEST DATABASE ONLY: YES")

temp_dir.cleanup()
