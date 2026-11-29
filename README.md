# CodeSync

CodeSync is a browser-based code editor for running Python, JavaScript, TypeScript, and Java. The React frontend sends code to a FastAPI backend, which runs it in an isolated Docker container.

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

Start the backend in a second terminal from the project root. On Windows PowerShell:

```powershell
cd backend
python -m venv venv
.\venv\Scripts\Activate.ps1
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload --port 8000
```
On Windows command prompt:

```command prompt
cd backend
python -m venv venv
venv\Scripts\activate
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload --port 8000
```
On macOS:

```sh
cd backend
python3 -m venv venv
source venv/bin/activate
python -m pip install -r requirements.txt
python -m uvicorn main:app --reload --port 8000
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

The backend listens on `http://localhost:8000`, which is the API address configured by the frontend in `frontend/src/api.js`.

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
