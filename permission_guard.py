
"""
JARVIS Personal AI - Permission Guard

Checks permission policy and claims genuine approval records.
This module never executes an operation.
"""

from approval_database import claim_approval


LEVEL_1_ALLOWED_ACTIONS = {
    "create_internal_task",
    "read_internal_task",
    "list_internal_tasks",
    "update_internal_task_status",
}

VALID_PERMISSION_LEVELS = {1, 2, 3}


def evaluate_permission(
    action,
    permission_level,
    request_id=None,
    expected_details=None,
):
    """
    Evaluate permission for a requested operation.

    Level 1:
        Allows explicitly listed internal operations.

    Level 2:
        Requires a genuine approved database record.
        The approval is atomically claimed.

    Level 3:
        Remains blocked until independent strong confirmation
        has been implemented.

    This function never executes an operation.
    """

    if not isinstance(action, str) or not action.strip():
        return False, "Invalid action name."

    action = action.strip()

    if (
        isinstance(permission_level, bool)
        or not isinstance(permission_level, int)
        or permission_level not in VALID_PERMISSION_LEVELS
    ):
        return False, "Invalid permission level."

    # Level 1: safe internal operations only.
    if permission_level == 1:
        if action not in LEVEL_1_ALLOWED_ACTIONS:
            return False, (
                "Blocked: operation is not on the "
                "Level 1 safe-operation allowlist."
            )

        return True, "Allowed: safe internal operation."

    # Level 2: require a real database approval.
    if permission_level == 2:

        if not isinstance(request_id, str) or not request_id.strip():
            return False, "A valid approval request ID is required."

        if (
            not isinstance(expected_details, str)
            or not expected_details.strip()
        ):
            return False, "Approved operation details are required."

        success, result = claim_approval(
            request_id=request_id,
            expected_action=action,
            expected_details=expected_details,
        )

        if not success:
            return False, (
                "Approval verification failed: " + str(result)
            )

        return True, {
            "message": (
                "Approval verified and claimed. "
                "No operation was executed."
            ),
            "approval": result,
        }

    # Level 3: do not accept an ordinary Boolean as strong proof.
    if permission_level == 3:
        return False, (
            "Blocked: Level 3 requires an independent "
            "strong-confirmation mechanism that is not "
            "implemented yet."
        )

    return False, "Operation blocked by permission policy."
