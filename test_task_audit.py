import task_engine as te
from pathlib import Path

test_db = Path(__file__).resolve().parent / "task_audit_test.db"

if test_db.exists():
    test_db.unlink()

te.TASK_DATABASE = test_db
test_checkpoint = (
    Path(__file__).resolve().parent
    / "task_audit_test_checkpoint.json"
)

if test_checkpoint.exists():
    test_checkpoint.unlink()

te.AUDIT_CHECKPOINT = test_checkpoint

def check(label, condition):
    print(f"{'PASS' if condition else 'FAIL'}: {label}")
    if not condition:
        raise AssertionError(label)

print("\n--- TASK AUDIT TESTS ---")

# Test 1: Create task
ok, task1 = te.create_task(
    task_type="internal_test",
    description="Test task status audit."
)
check("Task creation", ok)

task1_id = task1["task_id"]

# Test 2: Pending -> running
ok, _ = te.update_task_status(task1_id, "running")
check("Pending to running", ok)

# Test 3: Running -> completed
ok, _ = te.update_task_status(task1_id, "completed")
check("Running to completed", ok)

# Test 4: Create and cancel pending task
ok, task2 = te.create_task(
    task_type="internal_test",
    description="Test cancellation audit."
)
check("Second task creation", ok)

task2_id = task2["task_id"]

ok, _ = te.cancel_task(task2_id)
check("Pending task cancellation", ok)

# Test 5: Create interrupted task
ok, task3 = te.create_task(
    task_type="internal_test",
    description="Test recovery audit."
)
check("Third task creation", ok)

task3_id = task3["task_id"]

ok, _ = te.update_task_status(task3_id, "running")
check("Prepare interrupted task", ok)

# Test 6: Recover interrupted task
ok, message = te.recover_interrupted_tasks()
print(message)
check("Startup recovery", ok)

task3_record = te.get_task(task3_id)
check(
    "Interrupted task marked uncertain",
    task3_record["status"] == "uncertain"
)

# Test 7: Repeat recovery
ok, message = te.recover_interrupted_tasks()
print(message)
check("Repeated recovery", ok)

# Test 8: Verify audit records
with te.get_connection() as connection:
    audit_rows = connection.execute("""
        SELECT task_id, previous_status, new_status
        FROM task_audit
        ORDER BY audit_id
    """).fetchall()

    audit = [
        (row["task_id"], row["previous_status"], row["new_status"])
        for row in audit_rows
    ]

check(
    "Creation audit",
    (task1_id, None, "pending") in audit
)

check(
    "Completion audit",
    (task1_id, "running", "completed") in audit
)

check(
    "Cancellation audit",
    (task2_id, "pending", "cancelled") in audit
)

check(
    "Recovery audit",
    (task3_id, "running", "uncertain") in audit
)

check(
    "No duplicate recovery audit",
    audit.count((task3_id, "running", "uncertain")) == 1
)

print("\n--- FINAL AUDIT RECORDS ---")
for entry in audit:
    print(entry)

print("\nALL AUDIT TESTS COMPLETED.")
# Test 9: Audit history reader
history = te.get_task_audit(task1_id)

check(
    "Audit history reader",
    len(history) == 3
)

check(
    "Audit history chronological order",
    [entry["new_status"] for entry in history]
    == ["pending", "running", "completed"]
)

# Test 10: Invalid input handling
check(
    "Invalid task ID rejected",
    te.get_task_audit("") == []
)

check(
    "Invalid limit rejected",
    te.get_task_audit(task1_id, 0) == []
)

check(
    "Boolean limit rejected",
    te.get_task_audit(task1_id, True) == []
)

# Test 11: Audit hash-chain integrity
chain_valid, chain_message = te.verify_audit_chain()

check(
    "Audit hash-chain integrity",
    chain_valid
)

print(chain_message)

# Test 12: Checkpoint verification
checkpoint_valid, checkpoint_message = (
    te.verify_audit_checkpoint()
)

check(
    "Audit checkpoint verification",
    checkpoint_valid
)

print(checkpoint_message)

# Test 13: Detect corrupted checkpoint
with te.AUDIT_CHECKPOINT.open("r", encoding="utf-8") as file:
    checkpoint_data = __import__("json").load(file)

checkpoint_data["record_count"] += 1

with te.AUDIT_CHECKPOINT.open("w", encoding="utf-8") as file:
    __import__("json").dump(checkpoint_data, file)

corrupt_valid, corrupt_message = te.verify_audit_checkpoint()

check(
    "Corrupted checkpoint detected",
    not corrupt_valid
)

print(corrupt_message)

print(f"\nTOTAL TESTS PASSED: {passed if 'passed' in globals() else 'See PASS/FAIL results above'}")
