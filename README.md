# JARVIS Personal AI

A local AI personal assistant built with Python and Ollama.

## Overview

JARVIS Personal AI is a personal AI assistant project designed to provide a local-first AI experience. It combines a locally running language model with Python-based modules for task management, permission checks, Gmail integration and audit tracking.

The project is under active development, with a focus on privacy, safety and reliable task management.

## Current Features

- **Local AI:** Uses Ollama to run a local language model.
- **Task management:** Creates and tracks internal tasks using SQLite.
- **Permission control:** Implements permission levels and approval checks.
- **Approval management:** Stores and validates approval records.
- **Gmail integration:** Includes OAuth-based Gmail functionality.
- **Audit logging:** Maintains task history with SHA-256 hash-chain integrity checks.
- **Recovery handling:** Detects interrupted tasks and marks them as uncertain.
- **Process locking:** Helps prevent multiple application instances from running simultaneously.

## Technology Stack

- Python
- Ollama
- SQLite
- Gmail API
- Google OAuth 2.0
- Git and GitHub

## Project Structure

| File | Purpose |
|---|---|
| `main.py` | Main application |
| `task_engine.py` | Task management and audit tracking |
| `permission_guard.py` | Permission validation |
| `approval_database.py` | Approval record management |
| `remote_approval.py` | Remote approval handling |
| `gmail_sender.py` | Gmail integration |
| `jarvis_process_lock.py` | Process locking |
| `test_*.py` | Automated tests |

## Installation

1. Install Python and Git.
2. Install [Ollama](https://ollama.com/).
3. Clone this repository:

```bash
git clone https://github.com/jtukurkalambaina-alt/jarvis-personal-ai.git
cd jarvis-personal-ai
```

4. Create a virtual environment:

```bash
python -m venv .venv
```

5. Activate the environment on Windows:

```powershell
.\.venv\Scripts\Activate.ps1
```

6. Install the required Python packages:

```bash
pip install -r requirements.txt
```

7. Download the model:

```bash
ollama pull llama3.2
```

8. Configure Gmail OAuth credentials locally if Gmail functionality is needed.
9. Start the application:

```bash
python main.py
```

## Testing

Run the permission tests:

```bash
python test_permission_guard.py
```

Run the task audit tests:

```bash
python test_task_audit.py
```

## Security

- OAuth credentials and tokens must remain private.
- Local databases and personal memory files are excluded from version control.
- External actions require permission checks.
- Approval validation and task execution are separate operations.
- The project is not yet a production-ready autonomous execution system.

## Development Status

JARVIS Personal AI is an ongoing personal software engineering project. Its task management, permission validation and audit integrity tests currently pass.

Further development includes expanding assistant capabilities, improving integrations and strengthening safe authorization workflows.

## Author

**Jamilu Tukur Kalambaina**

GitHub: [@jtukurkalambaina-alt](https://github.com/jtukurkalambaina-alt)
