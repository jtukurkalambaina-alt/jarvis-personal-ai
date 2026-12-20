from email.utils import parseaddr
from email.mime.text import MIMEText

import base64
import hashlib
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from gmail_sender import connect_gmail
from approval_database import (
    load_approvals,
    create_approval_record,
    update_gmail_message_metadata,
    transition_approval,
    mark_as_executed as database_mark_as_executed,
)

BASE_DIR = Path(__file__).resolve().parent
APPROVAL_EMAIL = "jamilukalambainatukur@gmail.com"
APPROVAL_EXPIRY_MINUTES = 10


def generate_approval_code():
    """Generate a unique, unpredictable approval code."""
    return secrets.token_urlsafe(24)


def hash_approval_code(code):
    """Hash an approval code before storing it."""
    return hashlib.sha256(code.encode("utf-8")).hexdigest()


def get_expiry_time():
    expiry = datetime.now(timezone.utc) + timedelta(
        minutes=APPROVAL_EXPIRY_MINUTES
    )
    return expiry.isoformat()


def create_approval_request(action, details):
    """Create a new request in SQLite and return its one-time code."""

    if not isinstance(action, str) or not action.strip():
        raise ValueError("Action must be a non-empty string.")

    if not isinstance(details, str) or not details.strip():
        raise ValueError("Details must be a non-empty string.")

    request_id = secrets.token_hex(8)
    approval_code = generate_approval_code()

    request = {
        "request_id": request_id,
        "action": action.strip(),
        "details": details.strip(),
        "code_hash": hash_approval_code(approval_code),
        "created_at": datetime.now(timezone.utc).isoformat(),
        "expires_at": get_expiry_time(),
        "status": "pending",
        "executed": False,
        "processed_message_ids": [],
        "gmail_message_id": None,
        "gmail_thread_id": None,
    }

    saved, message = create_approval_record(request)

    if not saved:
        raise RuntimeError(
            f"Approval request was not saved: {message}"
        )

    return {
        "request_id": request_id,
        "approval_code": approval_code,
        "action": request["action"],
        "details": request["details"],
        "expires_at": request["expires_at"],
    }
def validate_approval_code(request_id, approval_code):
    """Check a code without approving the request."""
    request = load_approvals().get(request_id)
    if not request:
        return False, "Approval request not found."
    if request.get("status") != "pending":
        return False, "This request is no longer pending."
    if request.get("executed", False):
        return False, "This request has already been executed."
    if not isinstance(approval_code, str) or not approval_code:
        return False, "Approval code is missing."

    try:
        expiry = datetime.fromisoformat(request["expires_at"])
        if expiry.tzinfo is None:
            raise ValueError("Timezone missing")
    except (KeyError, TypeError, ValueError):
        return False, "Invalid approval expiration information."

    if datetime.now(timezone.utc) >= expiry:
        return False, "Approval request has expired."

    supplied_hash = hash_approval_code(approval_code)
    stored_hash = request.get("code_hash", "")
    if not isinstance(stored_hash, str) or not secrets.compare_digest(
        supplied_hash, stored_hash
    ):
        return False, "Invalid approval code."
    return True, "Approval code is valid."


def send_approval_email(service, request):
    """Send an approval request. Persist Gmail IDs after Gmail confirms send."""
    required = ("request_id", "approval_code", "action", "details", "expires_at")
    if not all(key in request for key in required):
        raise ValueError("Approval email request is missing required fields.")

    request_id = request["request_id"]
    approval_code = request["approval_code"]
    subject = f"JARVIS Approval Request - {request_id}"
    body = f"""JARVIS PERSONAL AI - ACTION APPROVAL

An action requires your approval.

Action:
{request["action"]}

Details:
{request["details"]}

Request ID:
{request_id}

To approve, reply with:
APPROVE {request_id} {approval_code}

To reject, reply with:
REJECT {request_id} {approval_code}

This request expires at:
{request["expires_at"]}

If you did not initiate this request, do not approve it.
"""
    email = MIMEText(body, "plain", "utf-8")
    email["to"] = APPROVAL_EMAIL
    email["subject"] = subject
    encoded_message = base64.urlsafe_b64encode(
        email.as_bytes()
    ).decode("utf-8")

    result = service.users().messages().send(
        userId="me", body={"raw": encoded_message}
    ).execute()

    saved, message = update_gmail_message_metadata(
        request_id, result.get("id"), result.get("threadId")
    )
    if not saved:
        raise RuntimeError(
            "Gmail sent the approval email, but saving its IDs failed: " + message
        )
    return result


def read_gmail_messages(service, max_results=10):
    """Retrieve recent inbox messages and verification details."""
    results = service.users().messages().list(
        userId="me", labelIds=["INBOX"], maxResults=max_results
    ).execute()

    email_list = []
    for item in results.get("messages", []):
        message = service.users().messages().get(
            userId="me", id=item["id"], format="full"
        ).execute()
        payload = message.get("payload", {})
        headers = payload.get("headers", [])
        sender = subject = ""
        for header in headers:
            name = header.get("name", "").lower()
            if name == "from":
                sender = header.get("value", "")
            elif name == "subject":
                subject = header.get("value", "")
        email_list.append({
            "message_id": message.get("id"),
            "thread_id": message.get("threadId"),
            "sender": sender,
            "subject": subject,
            "headers": headers,
            "payload": payload,
            "internal_date": message.get("internalDate"),
        })
    return email_list


def get_pending_approval_replies(service):
    """Find candidate replies in the original Gmail threads; does not approve."""
    approvals = load_approvals()
    candidates = []

    for request_id, request in approvals.items():
        if request.get("status") != "pending" or request.get("executed", False):
            continue
        thread_id = request.get("gmail_thread_id")
        if not thread_id:
            continue

        thread = service.users().threads().get(
            userId="me", id=thread_id, format="full"
        ).execute()

        for message in thread.get("messages", []):
            message_id = message.get("id")
            if not message_id or message_id == request.get("gmail_message_id"):
                continue
            if message_id in request.get("processed_message_ids", []):
                continue

            payload = message.get("payload", {})
            headers = payload.get("headers", [])
            sender = subject = ""
            for header in headers:
                name = header.get("name", "").lower()
                if name == "from":
                    sender = header.get("value", "")
                elif name == "subject":
                    subject = header.get("value", "")

            if request_id not in subject:
                continue

            candidates.append({
                "request_id": request_id,
                "message_id": message_id,
                "thread_id": thread_id,
                "sender": sender,
                "subject": subject,
                "headers": headers,
                "payload": payload,
            })
    return candidates


def extract_email_body(payload):
    """Extract readable plain-text content from a Gmail MIME payload."""
    if payload.get("mimeType") == "text/plain":
        data = payload.get("body", {}).get("data", "")
        if data:
            try:
                decoded = base64.urlsafe_b64decode(data)
                return decoded.decode("utf-8", errors="replace")
            except (ValueError, TypeError):
                return ""

    for part in payload.get("parts", []):
        body = extract_email_body(part)
        if body:
            return body
    return ""

def process_pending_approval_replies(service):
    """
    Process incoming remote approval replies.

    This records approval or rejection only.
    It never executes the requested action.
    """

    candidates = get_pending_approval_replies(service)
    results = []

    for candidate in candidates:
        body = extract_email_body(candidate.get("payload", {}))

        command = parse_remote_decision_body(body)

        if not command:
            continue

        decision = {
            "approve": "approved",
            "reject": "rejected",
        }.get(command["decision"])

        if not decision:
            continue

        if command["request_id"] != candidate["request_id"]:
            results.append({
                "request_id": candidate["request_id"],
                "success": False,
                "message": "Request ID mismatch.",
            })
            continue

        success, message = process_remote_decision(
            decision=decision,
            request_id=command["request_id"],
            approval_code=command["approval_code"],
            sender=candidate["sender"],
            headers=candidate["headers"],
            thread_id=candidate["thread_id"],
            message_id=candidate["message_id"],
        )

        results.append({
            "request_id": candidate["request_id"],
            "success": success,
            "message": message,
        })

    return results


def is_authorized_sender(sender):
    """Require the exact configured Gmail address in the From field."""
    _, email_address = parseaddr(sender or "")
    return email_address.lower() == APPROVAL_EMAIL.lower()


def has_valid_email_authentication(headers):
    """
    Require Gmail's Authentication-Results to report SPF, DKIM and DMARC pass.
    This is an additional check, not standalone proof of sender identity.
    """
    expected_domain = APPROVAL_EMAIL.rsplit("@", 1)[1].lower()
    for header in headers or []:
        if header.get("name", "").lower() != "authentication-results":
            continue
        value = header.get("value", "").lower().strip()
        authserv_id = value.split(";", 1)[0].strip()
        if authserv_id != "mx.google.com":
            continue

        checks = (
            re.search(r"\bspf=pass\b", value),
            re.search(r"\bdkim=pass\b", value),
            re.search(r"\bdmarc=pass\b", value),
            re.search(
                rf"\bheader\.from={re.escape(expected_domain)}\b", value
            ),
        )
        if all(checks):
            return True
    return False


def process_remote_decision(
    decision, request_id, approval_code, sender, headers, thread_id, message_id
):
    """
    Validate and record an incoming remote decision.
    This function does not execute the requested action.
    """
    if decision not in ("approved", "rejected"):
        return False, "Invalid decision."
    if not is_authorized_sender(sender):
        return False, "Unauthorized sender."
    if not has_valid_email_authentication(headers):
        return False, "Email authentication failed."
    if not message_id:
        return False, "Missing Gmail message ID."

    request = load_approvals().get(request_id)
    if not request:
        return False, "Approval request not found."
    if request.get("status") != "pending":
        return False, "This request is no longer pending."
    if request.get("executed", False):
        return False, "This request has already been executed."
    if not request.get("gmail_thread_id") or thread_id != request["gmail_thread_id"]:
        return False, "Email does not belong to the original approval thread."
    if message_id in request.get("processed_message_ids", []):
        return False, "This email has already been processed."

    valid, message = validate_approval_code(request_id, approval_code)
    if not valid:
        return False, message

    # The database rechecks status, expiry and duplicate message ID atomically.
    return transition_approval(
        request_id=request_id,
        new_status=decision,
        message_id=message_id,
    )


def approve_approval(
    request_id, approval_code, sender, headers, thread_id, message_id
):
    return process_remote_decision(
        "approved", request_id, approval_code, sender, headers, thread_id, message_id
    )


def reject_approval(
    request_id, approval_code, sender, headers, thread_id, message_id
):
    return process_remote_decision(
        "rejected", request_id, approval_code, sender, headers, thread_id, message_id
    )


def mark_as_executed(request_id):
    """
    Record an execution state after a separate executor has completed the action.
    This function does not run the action and is not an exactly-once guarantee.
    """
    return database_mark_as_executed(request_id)


def connect_approval_gmail():
    """Connect JARVIS to Gmail for remote approvals."""
    service = connect_gmail()
    if service:
        print("JARVIS remote approval Gmail connected.")
    return service

def parse_remote_decision_body(body):
    """
    Accept an approval command only when it is the first
    non-empty line of the newly written email reply.

    This prevents quoted approval instructions from being
    mistaken for a new approval.
    """

    if not isinstance(body, str):
        return None

    lines = body.replace("\r\n", "\n").split("\n")

    first_line = next(
        (line.strip() for line in lines if line.strip()),
        ""
    )

    pattern = re.compile(
        r"(APPROVE|REJECT)\s+"
        r"([a-f0-9]{16})\s+"
        r"([A-Za-z0-9_-]{32})",
        re.IGNORECASE
    )

    match = pattern.fullmatch(first_line)

    if not match:
        return None

    return {
        "decision": match.group(1).lower(),
        "request_id": match.group(2).lower(),
        "approval_code": match.group(3),
    }
