import hashlib
import tempfile
import json

from pathlib import Path
from datetime import datetime, timezone, timedelta

import approval_database as db
import permission_guard as guard


# --------------------------------------------------
# ISOLATED TEST DATABASES
# --------------------------------------------------

temp_dir = tempfile.TemporaryDirectory()
test_dir = Path(temp_dir.name)

db.DATABASE_FILE = test_dir / "test_approvals.db"
db.JSON_FILE = test_dir / "test_pending_approvals.json"


def check(label, condition):
    print(f"{'PASS' if condition else 'FAIL'}: {label}")

    if not condition:
        raise AssertionError(label)


def create_test_approval(
    request_id,
    action,
    details,
    status="approved",
    expires_minutes=10,
):
    """Create a test approval directly in the isolated database."""

    db.initialize_database()

    expires_at = (
        datetime.now(timezone.utc)
        + timedelta(minutes=expires_minutes)
    ).isoformat()


    record = {
        "request_id": request_id,
        "code_hash": hashlib.sha256(
            b"test-approval-code"
        ).hexdigest(),
        "action": action,
        "details": details,
        "status": "pending",
        "executed": False,
        "created_at": datetime.now(timezone.utc).isoformat(),
        "expires_at": expires_at,
        "processed_message_ids": [],
    }

    if status == "approved":
        # Insert pending first, then use the real transition function.
        ok, message = db.create_approval_record(record)
        check("Create pending approval " + request_id, ok)

        ok, message = db.transition_approval(
            request_id=request_id,
            new_status="approved",
            message_id="test-message-" + request_id,
        )
        check("Approve test request " + request_id, ok)

    else:
        record["status"] = status
        ok, message = db.create_approval_record(record)
        check("Create test approval " + request_id, ok)

# --------------------------------------------------
# TESTS
# --------------------------------------------------

try:
    print("\n--- PERMISSION GUARD TESTS ---")

    # Test 1: Level 1 allowed action
    ok, result = guard.evaluate_permission(
        "create_internal_task",
        1,
    )
    check("Level 1 allows safe internal action", ok)

    # Test 2: Level 1 rejects unauthorized action
    ok, result = guard.evaluate_permission(
        "send_external_email",
        1,
    )
    check("Level 1 blocks external email", not ok)

    # Test 3: Level 2 rejects missing request ID
    ok, result = guard.evaluate_permission(
        "send_external_email",
        2,
        expected_details="Send approved test email",
    )
    check("Level 2 rejects missing approval ID", not ok)

    # Test 4: Level 2 rejects missing details
    ok, result = guard.evaluate_permission(
        "send_external_email",
        2,
        request_id="missing-details",
    )
    check("Level 2 rejects missing details", not ok)

    # Test 5: Level 2 rejects nonexistent approval
    ok, result = guard.evaluate_permission(
        "send_external_email",
        2,
        request_id="does-not-exist",
        expected_details="Send approved test email",
    )
    check("Level 2 rejects nonexistent approval", not ok)

    # Test 6: Create a genuine approved test request
    create_test_approval(
        "test-approval-001",
        "send_external_email",
        "Send approved test email",
    )

    # Test 7: Reject incorrect action
    ok, result = guard.evaluate_permission(
        "delete_external_file",
        2,
        request_id="test-approval-001",
        expected_details="Send approved test email",
    )
    check("Level 2 rejects incorrect action", not ok)

    # Test 8: Reject incorrect details
    ok, result = guard.evaluate_permission(
        "send_external_email",
        2,
        request_id="test-approval-001",
        expected_details="Different operation",
    )
    check("Level 2 rejects incorrect details", not ok)

    # Test 9: Correct approval succeeds
    ok, result = guard.evaluate_permission(
        "send_external_email",
        2,
        request_id="test-approval-001",
        expected_details="Send approved test email",
    )
    check("Level 2 accepts matching approval", ok)

    # Test 10: Confirm permission check does not execute action
    check(
        "Permission result confirms no action executed",
        result["approval"]["status"] == "executing"
        and "No operation was executed" in result["message"],
    )
    # Test 11: Same approval cannot be claimed twice
    ok, result = guard.evaluate_permission(
        "send_external_email",
        2,
        request_id="test-approval-001",
        expected_details="Send approved test email",
    )
    check("Level 2 rejects duplicate claim", not ok)

    # Test 12: Level 3 remains blocked
    ok, result = guard.evaluate_permission(
        "delete_external_file",
        3,
    )
    check("Level 3 remains blocked", not ok)

    # Test 13: Invalid permission level
    ok, result = guard.evaluate_permission(
        "create_internal_task",
        4,
    )
    check("Invalid permission level rejected", not ok)

    # Test 14: Boolean permission level rejected
    ok, result = guard.evaluate_permission(
        "create_internal_task",
        True,
    )
    check("Boolean permission level rejected", not ok)

    # Test 15: Invalid action rejected
    ok, result = guard.evaluate_permission(
        "",
        1,
    )
    check("Empty action rejected", not ok)

    print("\nALL PERMISSION GUARD TESTS PASSED.")

finally:
    # Close temporary database connections and remove test files.
    temp_dir.cleanup()
    print("\nTemporary test database cleanup completed.")
