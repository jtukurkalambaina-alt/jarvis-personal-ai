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
            "action": "test_internal_action",
            "details": "Temporary approval transition test",
            "code_hash": "b" * 64,
            "processed_message_ids": [],
            "expires_at": (
                datetime.now(timezone.utc)
                + timedelta(minutes=10)
            ).isoformat(),
            "created_at": datetime.now(timezone.utc).isoformat()
        }

    print("CREATE APPROVE TEST:",
          db.create_approval_record(make_record("TEST-APPROVE-001")))

    print("CREATE REJECT TEST:",
          db.create_approval_record(make_record("TEST-REJECT-001")))

    print("SAVE GMAIL METADATA:",
          db.update_gmail_message_metadata(
              "TEST-APPROVE-001",
              "gmail-message-001",
              "gmail-thread-001"
          ))

    print("APPROVE REQUEST:",
          db.transition_approval(
              "TEST-APPROVE-001",
              "approved",
              "gmail-message-002"
          ))

    print("REJECT ALREADY APPROVED:",
          db.transition_approval(
              "TEST-APPROVE-001",
              "rejected",
              "gmail-message-003"
          ))

    print("REJECT SECOND REQUEST:",
          db.transition_approval(
              "TEST-REJECT-001",
              "rejected",
              "gmail-message-004"
          ))

    print("REUSE GMAIL MESSAGE ID:",
          db.transition_approval(
              "TEST-REJECT-001",
              "approved",
              "gmail-message-002"
          ))

    with db.get_connection() as connection:
        rows = connection.execute("""
            SELECT request_id, status, executed,
                   gmail_message_id, gmail_thread_id
            FROM approvals
            ORDER BY request_id
        """).fetchall()

        print("FINAL DATABASE RECORDS:")
        for row in rows:
            print(dict(row))

    print("TEMPORARY DATABASE ONLY: YES")
