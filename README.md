# 🤖 Local Agent Companion

An offline-first, privacy-preserving AI agent running 100% locally on a laptop using `qwen2.5:1.5b` via Ollama, with remote mobile supervision over local HTTPS and Server-Sent Events (SSE) — without screen sharing or cloud inference.

## 🚀 Key Features

- **100% Local Inference (~1.23 GB RAM Footprint):** Runs `qwen2.5:1.5b` via Ollama on CPU (~1.23 GB combined working set across `llama-server`, `ollama`, and FastAPI), within a 5–6 GB RAM ceiling.

- **Workspace-Confined File Tools:**
  - `list_files`: Lists files and folders inside `workspace/`.
  - `search_files`: Searches files within `workspace/` while blocking path traversal (`..`, drive letters, and symlinks/junctions outside `workspace/`).
  - `move_by_type`: Organizes matching files by extension into target folders inside `workspace/`.

- **Human-in-the-Loop Approval Gate:** File modification plans are stored in SQLite (`database/approvals.db`) and executed only after explicit approval or rejection from the mobile or desktop dashboard.

- **Real-Time SSE Streaming & Task History:** Streams live execution events (`received`, `thinking`, `tool_selected`, `needs_approval`, `approved`/`rejected`, `file`, `done`, `cancelled`) via Server-Sent Events and persists task records in SQLite (`database/history.db`).

- **Sandboxed Python Execution (`/api/sandbox/run`):** Validates code through static AST inspection (`backend/sandbox_exec.py`), blocking imports, dunder attributes, and unsafe builtins before executing inside an isolated subprocess (`python -I -B`) in `workspace/` with a 5-second timeout.

- **Live System Monitoring (`/api/system`):** Exposes real-time CPU, RAM, and disk metrics using `psutil`.

- **Authenticated Remote Mobile Supervision:** Session-based password login with rate limiting, `TrustedHostMiddleware`, and `mkcert` local HTTPS certificates over a mobile hotspot to Android Chrome.

---

## 🏗️ Project Structure

```text
LocalAgentCompanion/
│
├── backend/
│   ├── main.py           # FastAPI app, REST/SSE routes, authentication and static UI
│   ├── agent.py          # Local Ollama structured JSON tool-calling engine
│   ├── tools.py          # Workspace-confined file listing and search
│   ├── organize.py       # File organization planning and execution
│   ├── approvals.py      # SQLite pending approval queue
│   ├── history.py        # SQLite persistent task history
│   ├── tasks.py          # Async task runner, cancellation and SSE stream
│   ├── sandbox_exec.py   # AST validation and isolated Python execution
│   ├── auth.py           # Password setup and session authentication
│   └── requirements.txt
│
├── frontend/
│   ├── src/
│   │   ├── App.tsx       # Dashboard, system stats, chat, approvals and history
│   │   ├── Root.tsx      # Login and authentication gate
│   │   └── api.ts        # Typed fetch and SSE helpers
│   └── package.json
│
├── workspace/            # Sandboxed working directory
├── database/             # Local SQLite databases and TLS certificates (gitignored)
└── README.md
```

---

## ⚙️ Setup & Installation (Windows)

### 1. Prerequisites

Install the following:

- Python 3.11+
- Node.js 20.19+ / 22+
- [Ollama](https://ollama.com/)
- [mkcert](https://github.com/FiloSottile/mkcert)

Download the required AI model:

```powershell
ollama pull qwen2.5:1.5b
```

### 2. Backend Setup & Dashboard Build

```powershell
cd backend

py -m venv .venv

.\.venv\Scripts\python.exe -m pip install -r requirements.txt psutil

.\.venv\Scripts\python.exe auth.py

cd ..\frontend

npm.cmd install

npm.cmd run build
```

### 3. Run Locally (Desktop)

```powershell
cd ..\backend

.\.venv\Scripts\python.exe -m uvicorn main:app --host 127.0.0.1 --port 8000 --timeout-graceful-shutdown 3
```

Open your browser:

```text
http://127.0.0.1:8000
```

### 4. Remote Mobile Supervision (HTTPS over Hotspot)

Connect your laptop and Android phone to the same mobile hotspot.

Generate local HTTPS certificates:

```powershell
cd ..\backend

$ip = (Get-NetIPAddress -AddressFamily IPv4 -InterfaceAlias "Wi-Fi").IPAddress

mkcert -cert-file ..\database\cert.pem -key-file ..\database\key.pem $ip

$env:LAC_HOSTS = $ip

"Open this on your phone: https://${ip}:8000"
```

Start the HTTPS server:

```powershell
.\.venv\Scripts\python.exe -m uvicorn main:app --host $ip --port 8000 --ssl-keyfile ..\database\key.pem --ssl-certfile ..\database\cert.pem --timeout-graceful-shutdown 3
```

Open the displayed HTTPS URL in Chrome on your Android phone.

The `mkcert` root CA must be installed and trusted on the phone for certificate validation to succeed.

Log in to access the dashboard and supervise your local AI agent remotely.

---

## 🔌 API Overview

| Method | Endpoint | Description |
|---|---|---|
| POST | `/api/login` | Session authentication |
| POST | `/api/logout` | End authenticated session |
| GET | `/api/health` | Backend, Ollama and model readiness |
| GET | `/api/system` | Live CPU, RAM and disk statistics |
| POST | `/api/tasks` | Queue a new agent task |
| GET | `/api/tasks/{task_id}/events` | Real-time SSE task stream |
| POST | `/api/tasks/{task_id}/cancel` | Cancel an active task |
| GET | `/api/operations` | List pending approval plans |
| POST | `/api/operations/{id}/approve` | Approve and execute a file operation |
| POST | `/api/operations/{id}/reject` | Reject a pending file operation |
| GET | `/api/history` | Retrieve persisted task history |
| POST | `/api/sandbox/run` | Execute AST-validated Python in an isolated subprocess |

---

## 🔐 Privacy & Security

Security is a core design principle of Local Agent Companion.

- Local LLM inference without cloud-based AI APIs.
- Workspace-confined file operations.
- Path traversal protection.
- Human approval before file modifications.
- Session-based authentication.
- Rate-limited login.
- HTTPS communication over a local network.
- Static AST inspection before Python execution.
- Isolated subprocess execution with a timeout.
- Sensitive databases, private keys and certificates excluded from Git tracking.

**Note:** The Python sandbox provides defense-in-depth but should not be considered a fully secure operating-system-level sandbox.

---

## 📊 Project Status

### Completed

- Local `qwen2.5:1.5b` tool-calling inference.
- Workspace-confined file tools.
- File organization functionality.
- SQLite-based approval queue.
- Real-time SSE activity streaming.
- SQLite task history.
- CPU, RAM and disk monitoring using `psutil`.
- AST validation and subprocess Python execution.
- Session-based authentication.
- Local HTTPS mobile supervision using `mkcert`.

### Future Scope

- Multi-network remote access using WireGuard VPN.
- Automated end-to-end testing.
- Additional workspace management tools.
- Improved agent task planning and execution.

---

## 🎯 Project Vision

The vision behind Local Agent Companion is to make personal AI assistance private, accessible and independent of cloud infrastructure.

Instead of relying on external AI services, the system uses a locally hosted language model to understand instructions and perform controlled tasks on the user's laptop.

Users can supervise their AI agent remotely through an Android phone, monitor system resources, approve file operations and observe task execution in real time.

**Your AI. Your Device. Your Data.**

---

## 👩‍💻 Developer

**Hasini Gali**

GitHub: [@HasiniGali](https://github.com/HasiniGali)

Project: Local Agent Companion

---

## 📄 License

Developed for educational, research and experimental purposes.
