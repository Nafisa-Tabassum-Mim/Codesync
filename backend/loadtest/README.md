# Feature 20: load testing and server stats

## Run it

Start the backend, the worker and Redis as usual, then from `backend/`:

```
./venv/Scripts/python.exe -m loadtest.room_load
```

The test:

- puts 20 people (the room limit) in one room;
- has each of them type 10 lines at the same time;
- checks that a 21st person is turned away;
- has 10 of them press Run together.

It prints the results and exits with 0 if every check passed.

Options:

- `--users 10`: fewer people.
- `--edits 40 --gap 0.05`: faster typing.
- `--runs 0`: skip the run part (no worker needed).
- `--json report.json`: also save the numbers.

It creates throwaway `loadtest-...@example.com` accounts and one room, and deletes both at the end. Use `--keep-accounts` to keep the accounts.

If a run is stopped half way, clear what it left behind:

```
./venv/Scripts/python.exe -m loadtest.cleanup
```

Only emails with the exact load-test shape are deleted: `loadtest-<14 digits>-<6 letters/digits>-<n>@example.com`. Accounts people made by hand are never touched. Deleting an account also deletes its rooms, memberships and activity. Both commands work on the database in `backend/.env`, so run them on the server's machine.

## Live numbers: `GET /api/stats`

Login needed. The response has counts only: no names, room links or code.

```json
{
  "uptimeSeconds": 512,
  "rooms": { "open": 1, "connections": 20, "largestRoom": 20, "maxPerRoom": 20 },
  "runs": { "available": true, "waiting": 6, "running": 2, "workerSlots": 2 }
}
```

## Results (Dec 18, one laptop: backend, worker and Docker all local, SQLite)

**Typing (20 people, 200 edits):**

- Edit reaches one person: median 11-13 ms, 95% 30-33 ms.
- Edit reaches everyone: median 14-15 ms, 95% 33-37 ms, slowest 40 ms.

**Fast typing (20 people, 800 edits, 20 a second each):**

- Edit reaches everyone: median 14 ms, 95% 23 ms.

**Correctness checks:**

- Every edit reached everyone: yes (0 missing).
- The same code ended up on all 20 screens: yes.
- A 21st person was turned away: yes (close code 4409).

**Runs (10 pressed at once):**

- Wait in the queue: median 0.8-1.4 s, slowest 2.5 s.
- Running time: median about 0.5 s.
- From pressing Run to seeing the result: median 1.7-2.4 s, slowest 3.4 s.

Runs wait because the worker runs 2 programs at a time (`WORKER_CONCURRENCY`). A second worker, or a higher value, cuts the wait.

Joining is slower: it takes about 3.5 s for all 20 to connect. Each join checks the room in the database, and SQLite handles one write at a time.

Voice (Feature 22, max 6 people) is not covered: it is peer to peer, so its audio never passes through this server.
