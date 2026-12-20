
import os
import base64
import re
from pathlib import Path
from email.mime.text import MIMEText
from google.auth.transport.requests import Request
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow
from googleapiclient.discovery import build

BASE_DIR = Path(__file__).resolve().parent

CREDENTIALS_FILE = BASE_DIR / "credentials.json"
TOKEN_FILE = BASE_DIR / "token.json"

SCOPES = [
    "https://www.googleapis.com/auth/gmail.send",
    "https://www.googleapis.com/auth/gmail.readonly"
]


def connect_gmail():
    """Connect JARVIS to the user's Gmail account."""

    creds = None

    if TOKEN_FILE.exists():
        creds = Credentials.from_authorized_user_file(
            str(TOKEN_FILE), SCOPES
        )

    if creds and creds.expired and creds.refresh_token:
        creds.refresh(Request())

    if not creds or not creds.valid:
        if not CREDENTIALS_FILE.exists():
            raise FileNotFoundError("credentials.json not found.")

        flow = InstalledAppFlow.from_client_secrets_file(
            str(CREDENTIALS_FILE), SCOPES
        )

        creds = flow.run_local_server(port=0)

    with open(TOKEN_FILE, "w", encoding="utf-8") as token_file:
        token_file.write(creds.to_json())

    service = build("gmail", "v1", credentials=creds)

    profile = service.users().getProfile(userId="me").execute()

    print("Connected Gmail:", profile.get("emailAddress"))

    return service


def send_email(service, recipient=None, subject=None, message=None):
    """
    Send an email after explicit user approval.

    JARVIS supplies available email details.
    Missing details are requested from the user.
    """

    print("\nJARVIS EMAIL ASSISTANT")

    if not recipient:
        recipient = input(
            "JARVIS: What is the recipient's email address? "
        ).strip()

    subject = subject or input("Email subject: ").strip()
    message = message or input("Email message: ").strip()

    if not recipient or not subject or not message:
        print("Email cancelled: all fields are required.")
        return None

    # Basic recipient email validation.
    if not re.fullmatch(
        r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,}",
        recipient
    ):
        print("Email cancelled: invalid recipient email address.")
        return None

    print("\n--- REVIEW YOUR EMAIL ---")
    print("To:", recipient)
    print("Subject:", subject)
    print("Message:", message)

    confirmation = input(
        "\nType SEND to approve: "
    ).strip()

    if confirmation.upper() != "SEND":
        print("Email cancelled. Nothing was sent.")
        return None

    email = MIMEText(message, "plain", "utf-8")
    email["to"] = recipient
    email["subject"] = subject

    encoded_message = base64.urlsafe_b64encode(
        email.as_bytes()
    ).decode("utf-8")

    result = service.users().messages().send(
        userId="me",
        body={"raw": encoded_message}
    ).execute()

    message_id = result.get("id")

    if not message_id:
        raise RuntimeError(
            "Gmail did not return a message ID. "
            "Sending could not be verified."
        )

    print("\nJARVIS: Email sent successfully!")
    print("Message ID:", message_id)

    return result
