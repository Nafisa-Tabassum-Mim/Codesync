# CodeSync

CodeSync is a browser-based code editor for running Python, JavaScript, TypeScript, and Java. The React frontend sends code to a FastAPI backend, which runs it in an isolated Docker container.

## Team

CSE470 (Software Engineering), Section 10, Group 3, Fall 2026, BRAC University

| Name | Student ID | GitHub |
|---|---|---|
| Dania Siddique | 24241088 | [dania-siddique](https://github.com/dania-siddique) |
| Mohsina Zabin | 22101360 | [mohsinazabin-pixel](https://github.com/mohsinazabin-pixel) |
| Nafisa Tabassum | 23301207 | [Nafisa-Tabassum-Mim](https://github.com/Nafisa-Tabassum-Mim) |
| Sarida Islam | 22201065 | [Sarida-Adity](https://github.com/Sarida-Adity) |

## Class diagram

### Version 1 (planned design)

![Class diagram, version 1](backend/docs/class-diagram-v1.jpg)

### Final version (as built)

![Class diagram, final version](backend/docs/class-diagram-final.png)

The source of the final diagram is [backend/docs/class-diagram-final.mmd](backend/docs/class-diagram-final.mmd) (Mermaid).

### What changed from version 1

- **Workspace, CodeFile, YjsDocument:** all files of a room live in one shared Yjs document. The server keeps open rooms live in `CollabHub` and saves the document as a `RoomSnapshot`; there is no separate table per file.
- **RoomInvitation** (token, expiry, max uses) became **RoomAccess**: one edit link and one view link per room, an optional password, and approval. Every new person sends a **RoomJoinRequest** that the owner approves or rejects.
- **RoomMembership** was split into **RoomMember** (who is in the room) and **RoomRole** (editor or viewer). The owner is `Room.ownerId`. **RoomRemovedMember** stops a removed person from coming back until the owner allows it.
- **Presence** is not stored: who is online and where their cursor is goes through `CollabHub` and Yjs awareness, in memory only.
- **VersionSnapshot** became **RoomVersion** (saved versions that can be restored).
- Chat and the activity log moved out of `Room` into their own classes, **RoomMessage** and **RoomEvent**.
- **ExecutionRunner / DockerExecutionRunner** became one **Runner** per language that runs in Docker; **ResourcePolicy** became **ResourceLimits** (CPU, memory, processes, time, output), with the per-user job and rate limits kept in Redis. An **ExecutionWorker** takes jobs from the Redis queue.
- New classes for features added later: **RoomComment** (line comments with replies), **Snippet**, **AiExplanation** (Explain this error), **RoomNote** (room description), **RoomActivity** (last used, for clean-up).
- **CodeEditor** is part of the React frontend, so it is not in the backend class diagram.
- IDs are integers, and each room has an unguessable `slug` for its link.

## Requirements

- Git
- Node.js and npm
- Python 3.10 or newer
- Docker Desktop (Windows/macOS) or Docker Engine (Linux), running locally

## Get the project

Clone the repository using its Git URL, then enter the project folder:

```sh
git clone <repository-url>
cd Codesync
```

Replace `<repository-url>` with the clone URL for this repository. If you already have the project folder, skip these commands.

## Set up and run

Install and start the frontend in one terminal:

```sh
cd frontend
npm ci
npm run dev
```

The Vite development server is available at `http://localhost:5173`.

Start the backend on port `5000` in a second terminal. On Windows PowerShell:

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload --port 5000
```
On Windows command prompt:

```command prompt
cd backend
python -m venv venv
venv\Scripts\activate
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload --port 5000
```
On macOS:

```sh
cd backend
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload --port 5000
```

Open `http://localhost:5173` in your browser. Keep Docker running while using the code runner.

### Code runner: Redis and the execution worker

Pressing **Run Code** puts a job on a Redis queue (BullMQ). A separate worker process takes jobs off the queue and runs each one in its own Docker container with CPU, memory, process, time and output limits. Without Redis and the worker, runs stay "Queued".

Start Redis once. It keeps running inside Docker until you stop it:

```sh
docker run -d --name codesync-redis -p 6379:6379 redis:7-alpine
```

Start the worker in a third terminal, from the `backend` folder with the virtual environment active:

```sh
python -m app.workers.execution_worker
```

On its first start the worker downloads the Python, Node and Java images, which can take a few minutes. Optional settings for `backend/.env`:

```text
REDIS_URL=redis://localhost:6379/0
WORKER_CONCURRENCY=2          # programs one worker runs at the same time
MAX_ACTIVE_JOBS_PER_USER=2    # queued + running jobs per user
```

Run the backend tests from the `backend` folder with `python -m pytest`. They need neither Redis nor Docker.

### AI help: Explain this error (optional)

When a run fails, the output panel shows **Explain this error**. The backend sends the code and the output to Groq's free API and shows the answer only to the person who asked. To switch it on, create a free key at https://console.groq.com/keys and add it to `backend/.env`:

```text
GROQ_API_KEY=your-key-here
GROQ_MODEL=openai/gpt-oss-120b      # optional
AI_EXPLAIN_PER_USER=5                # requests per user...
AI_EXPLAIN_WINDOW_MIN=10             # ...in this many minutes
AI_EXPLAIN_DAILY_LIMIT=200           # requests for the whole server in 24 hours
```

Restart the backend after changing `.env`. Without a key the button still shows and says AI help is not set up; nothing else changes. The code and output are sent to Groq and are not stored by CodeSync. The tests use a fake Groq server and need no key.

The backend listens on `http://127.0.0.1:5000`, proxied from `/api` (and `/api/ws`) in `frontend/vite.config.js`.

## Project structure

```text
backend/    FastAPI API and Docker-based code runner
database/   Database-related project files
frontend/   React application built with Vite
```

## Contributing

1. Create a branch for your change: `git switch your-change`.
2. Make and locally.
3. Commit with a clear message and push your branch.
4. Open a pull request describing what changed and how you checked it.

For frontend checks `npm run dev` from `frontend/`. For backend changes, make sure the API starts and try running code for the affected language through the app.
