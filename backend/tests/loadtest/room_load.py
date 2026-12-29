"""Feature 20: load test for one CodeSync room.

Puts up to 20 people (the room limit) in one room, has them all type at the
same time, then has some of them press Run together, and reports:

  * how long an edit takes to reach the other people in the room
    (median, 95th percentile, slowest; and how long until EVERYONE has it),
  * whether every edit reached everyone and all copies of the code ended the same,
  * whether a 21st person is turned away (the 20-per-room limit),
  * how long runs wait in the queue and how long they take,
  * the server's own numbers from GET /api/stats while the test runs.

Needs the backend running (and the worker + Docker for the run part):

    cd backend
    ./venv/Scripts/python.exe -m tests.loadtest.room_load
    ./venv/Scripts/python.exe -m tests.loadtest.room_load --users 10 --edits 20 --runs 0

It makes throwaway accounts (loadtest-...@example.com) and one room, and
deletes both at the end (--keep-accounts keeps the accounts). Accounts people
made by hand are never touched. The accounts are deleted straight from the
database in backend/.env, so run the test on the server's machine. Exit code 0
means every check passed.
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import statistics
import sys
import time
import uuid
from dataclasses import dataclass, field

import httpx
import websockets
from pycrdt import Doc, Text

from tests.loadtest.cleanup import delete_accounts

ROOM_LIMIT = 20  # MAX_CLIENTS_PER_ROOM on the server
ROOM_FULL = 4409  # close code the server uses when a room is full
MARKER = re.compile(r"\[\[e(\d+)\]\]")
PASSWORD = "loadtest-password"
RUN_CODE = "total = sum(i * i for i in range(200_000))\nprint(total)\n"
FINAL = {"completed", "failed", "cancelled"}


@dataclass
class Person:
    index: int
    http: httpx.AsyncClient
    email: str = ""
    doc: Doc = field(default_factory=Doc)
    ws: object = None
    seen: dict[int, float] = field(default_factory=dict)  # edit number -> when it arrived
    reader: asyncio.Task | None = None

    def __post_init__(self) -> None:
        self.text = self.doc.get("text", type=Text)
        self.text.observe(self._on_text)

    @property
    def name(self) -> str:
        return f"Load {self.index + 1}"

    def _on_text(self, event) -> None:
        now = time.perf_counter()
        for part in event.delta:
            inserted = part.get("insert")
            if isinstance(inserted, str):
                for number in MARKER.findall(inserted):
                    self.seen.setdefault(int(number), now)


# ---- numbers ---------------------------------------------------------------

def percentile(values: list[float], share: float) -> float:
    """share=0.95 -> the value 95% of the list is at or below (nearest rank)."""
    if not values:
        return 0.0
    ordered = sorted(values)
    rank = max(1, round(share * len(ordered) + 0.4999))  # ceil without math import
    return ordered[min(rank, len(ordered)) - 1]


def summarize_ms(values: list[float]) -> dict:
    ms = [v * 1000 for v in values]
    if not ms:
        return {"count": 0}
    return {
        "count": len(ms),
        "median": round(statistics.median(ms), 1),
        "p95": round(percentile(ms, 0.95), 1),
        "max": round(max(ms), 1),
    }


def edit_delays(people: list[Person], sent: dict[int, tuple[int, float]]) -> dict:
    """sent: edit number -> (sender index, when sent). Every other person should see it."""
    deliveries, reach_all, missing = [], [], 0
    for number, (sender, sent_at) in sent.items():
        arrivals = []
        for person in people:
            if person.index == sender:
                continue
            seen_at = person.seen.get(number)
            if seen_at is None:
                missing += 1
            else:
                arrivals.append(seen_at - sent_at)
        deliveries += arrivals
        if arrivals and len(arrivals) == len(people) - 1:
            reach_all.append(max(arrivals))
    return {
        "edits": len(sent),
        "deliveries": summarize_ms(deliveries),
        "reachEveryone": summarize_ms(reach_all),
        "missing": missing,
    }


# ---- talking to the server -------------------------------------------------

def loadtest_email(tag: str, index: int) -> str:
    return f"loadtest-{tag}-{index}@example.com"


async def sign_up(base: str, tag: str, index: int) -> Person:
    http = httpx.AsyncClient(base_url=base, timeout=60)
    person = Person(index=index, http=http, email=loadtest_email(tag, index))
    response = await http.post(
        "/api/auth/register",
        json={"name": person.name, "email": person.email, "password": PASSWORD},
    )
    response.raise_for_status()
    return person


def socket_url(base: str, slug: str) -> str:
    return base.replace("http://", "ws://").replace("https://", "wss://") + f"/api/ws/rooms/{slug}"


async def open_socket(person: Person, url: str, origin: str):
    cookie = "; ".join(f"{k}={v}" for k, v in person.http.cookies.items())
    return await websockets.connect(
        url, additional_headers={"Cookie": cookie}, origin=origin, max_size=8 * 1024 * 1024
    )


async def connect(person: Person, url: str, origin: str) -> None:
    """Open the room like a browser does: read the room's code until "synced"."""
    person.ws = await open_socket(person, url, origin)
    while True:
        message = await person.ws.recv()
        if isinstance(message, bytes):
            person.doc.apply_update(message)
        elif json.loads(message).get("type") == "synced":
            break
    person.reader = asyncio.create_task(read_forever(person))


async def read_forever(person: Person) -> None:
    try:
        async for message in person.ws:
            if isinstance(message, bytes):
                person.doc.apply_update(message)
    except websockets.ConnectionClosed:
        pass


async def type_edits(person: Person, count: int, gap: float, sent: dict, counter: list[int]) -> None:
    """Add `count` short lines, one every `gap` seconds, each with a unique marker."""
    for _ in range(count):
        counter[0] += 1
        number = counter[0]
        before = person.doc.get_state()
        person.text.insert(len(person.text), f"\n# [[e{number}]] typed by {person.name}")
        update = person.doc.get_update(before)
        sent[number] = (person.index, time.perf_counter())
        await person.ws.send(update)
        await asyncio.sleep(gap)


async def wait_for_everyone(people: list[Person], sent: dict, timeout: float) -> None:
    deadline = time.perf_counter() + timeout
    while time.perf_counter() < deadline:
        if all(len(p.seen) >= len(sent) for p in people):
            return
        await asyncio.sleep(0.05)


async def admit(owner: Person, slug: str, people: list[Person]) -> None:
    """Let people in the way the app does: they open the owner's edit link,
    which sends a join request, and the owner accepts every request."""
    if not people:
        return
    code = (await owner.http.get(f"/api/rooms/{slug}/access")).raise_for_status().json()["edit_code"]
    asked = await asyncio.gather(
        *(p.http.post(f"/api/rooms/{slug}/join", json={"invite": code}) for p in people)
    )
    for answer in asked:
        if answer.status_code not in (200, 202):
            answer.raise_for_status()
    pending = (await owner.http.get(f"/api/rooms/{slug}/join-requests")).raise_for_status().json()
    accepted = await asyncio.gather(
        *(owner.http.post(f"/api/rooms/{slug}/join-requests/{r['id']}/accept") for r in pending)
    )
    for answer in accepted:
        answer.raise_for_status()


async def room_full_check(base: str, tag: str, owner: Person, slug: str, url: str, origin: str) -> bool:
    """A 21st person who joined the room must be turned away with code 4409."""
    extra = await sign_up(base, tag, ROOM_LIMIT)
    try:
        await admit(owner, slug, [extra])
        ws = await open_socket(extra, url, origin)
        try:
            while True:
                await asyncio.wait_for(ws.recv(), timeout=10)
        except websockets.ConnectionClosed as closed:
            return closed.rcvd is not None and closed.rcvd.code == ROOM_FULL
        except asyncio.TimeoutError:
            await ws.close()
            return False
    finally:
        await extra.http.aclose()


async def run_once(person: Person) -> dict:
    started = time.perf_counter()
    response = await person.http.post("/api/jobs", json={"language": "python", "sourceCode": RUN_CODE, "stdin": ""})
    if response.status_code != 202:
        return {"ok": False, "error": f"{response.status_code} {response.text[:120]}"}
    job = response.json()
    while job["status"] not in FINAL:
        await asyncio.sleep(0.2)
        job = (await person.http.get(f"/api/jobs/{job['jobId']}")).json()
        if time.perf_counter() - started > 120:
            return {"ok": False, "error": "no result after 2 minutes"}
    waited = (job["startedAt"] - job["createdAt"]) if job.get("startedAt") else None
    ran = (job["finishedAt"] - job["startedAt"]) if job.get("startedAt") and job.get("finishedAt") else None
    verdict = (job.get("result") or {}).get("run", {}).get("verdict")
    return {
        "ok": job["status"] == "completed" and verdict == "ok",
        "status": job["status"],
        "verdict": verdict,
        "wait": waited,
        "run": ran,
        "total": time.perf_counter() - started,
    }


async def watch_stats(person: Person, peaks: dict, stop: asyncio.Event) -> None:
    while not stop.is_set():
        try:
            stats = (await person.http.get("/api/stats")).json()
            peaks["last"] = stats
            peaks["connections"] = max(peaks.get("connections", 0), stats["rooms"]["connections"])
            peaks["largestRoom"] = max(peaks.get("largestRoom", 0), stats["rooms"]["largestRoom"])
            if stats["runs"].get("available"):
                peaks["waitingRuns"] = max(peaks.get("waitingRuns", 0), stats["runs"]["waiting"])
                peaks["runningRuns"] = max(peaks.get("runningRuns", 0), stats["runs"]["running"])
        except Exception:
            pass
        try:
            await asyncio.wait_for(stop.wait(), timeout=0.5)
        except asyncio.TimeoutError:
            pass


# ---- the test --------------------------------------------------------------

async def main(args) -> int:
    base, origin = args.base_url.rstrip("/"), args.origin
    tag = f"{time.strftime('%Y%m%d%H%M%S')}-{uuid.uuid4().hex[:6]}"
    users = max(2, min(args.users, ROOM_LIMIT))
    # every account this run may make, the 21st person included
    emails = [loadtest_email(tag, i) for i in range(ROOM_LIMIT + 1)]
    try:
        return await run_test(args, base, origin, tag, users)
    finally:
        if args.keep_accounts:
            print("  kept the load-test accounts (--keep-accounts)")
        else:
            try:
                removed = await delete_accounts(emails)
                print(f"  deleted this run's {removed} load-test account(s)")
            except Exception as error:
                print(f"  could not delete the load-test accounts ({error}); run: python -m tests.loadtest.cleanup")


async def run_test(args, base: str, origin: str, tag: str, users: int) -> int:
    print(f"CodeSync load test: {users} people, {args.edits} edits each, {args.runs} runs, server {base}")

    people = await asyncio.gather(*(sign_up(base, tag, i) for i in range(users)))
    owner = people[0]
    room = (await owner.http.post("/api/rooms", json={"name": f"Load test {tag}", "language": "python"})).json()
    slug, url = room["slug"], socket_url(base, room["slug"])
    await admit(owner, slug, people[1:])

    peaks, stop = {}, asyncio.Event()
    watcher = asyncio.create_task(watch_stats(owner, peaks, stop))
    report: dict = {"people": users, "editsEach": args.edits}
    ok = True
    try:
        began = time.perf_counter()
        await asyncio.gather(*(connect(p, url, origin) for p in people))
        report["joinSeconds"] = round(time.perf_counter() - began, 2)
        print(f"  {users} people connected in {report['joinSeconds']} s")

        # everyone types at once
        sent, counter = {}, [0]
        await asyncio.gather(*(type_edits(p, args.edits, args.gap, sent, counter) for p in people))
        await wait_for_everyone(people, sent, timeout=15)
        delays = edit_delays(people, sent)
        texts = {str(p.text) for p in people}
        delays["sameCodeEverywhere"] = len(texts) == 1
        report["typing"] = delays
        d, r = delays["deliveries"], delays["reachEveryone"]
        print(f"  typing: {delays['edits']} edits, {d.get('count', 0)} deliveries")
        print(f"    edit reaches one person:  median {d.get('median')} ms, 95% {d.get('p95')} ms, slowest {d.get('max')} ms")
        print(f"    edit reaches everyone:    median {r.get('median')} ms, 95% {r.get('p95')} ms, slowest {r.get('max')} ms")
        print(f"    missing deliveries: {delays['missing']}, same code on every screen: {delays['sameCodeEverywhere']}")
        ok &= delays["missing"] == 0 and delays["sameCodeEverywhere"]

        if users == ROOM_LIMIT:
            turned_away = await room_full_check(base, tag, owner, slug, url, origin)
            report["21stPersonTurnedAway"] = turned_away
            print(f"  21st person turned away (room limit {ROOM_LIMIT}): {turned_away}")
            ok &= turned_away

        if args.runs:
            runners = people[: min(args.runs, users)]
            results = await asyncio.gather(*(run_once(p) for p in runners))
            failed = [r for r in results if not r["ok"]]
            report["runs"] = {
                "count": len(results),
                "failed": len(failed),
                "errors": [r.get("error") or r.get("verdict") or r.get("status") for r in failed],
                "queueWait": summarize_ms([r["wait"] for r in results if r.get("wait") is not None]),
                "runTime": summarize_ms([r["run"] for r in results if r.get("run") is not None]),
                "pressRunToResult": summarize_ms([r["total"] for r in results if "total" in r]),
            }
            runs = report["runs"]
            print(f"  runs: {runs['count']} pressed at once, {runs['failed']} failed {runs['errors'] or ''}")
            for label, key in (("waiting in queue", "queueWait"), ("running", "runTime"), ("Run to result", "pressRunToResult")):
                s = runs[key]
                print(f"    {label:17} median {s.get('median')} ms, 95% {s.get('p95')} ms, slowest {s.get('max')} ms")
            ok &= not failed
    finally:
        stop.set()
        await watcher
        for p in people:
            if p.ws is not None:
                await p.ws.close()
            if p.reader is not None:
                await p.reader
        await owner.http.delete(f"/api/rooms/{room['id']}")
        await asyncio.gather(*(p.http.aclose() for p in people))

    report["serverStats"] = {k: v for k, v in peaks.items() if k != "last"}
    report["passed"] = bool(ok)
    print(f"  server /api/stats peaks: {report['serverStats']}")
    print("PASSED" if ok else "FAILED")
    if args.json:
        with open(args.json, "w", encoding="utf-8") as out:
            json.dump(report, out, indent=2)
        print(f"  report saved to {args.json}")
    return 0 if ok else 1


def parse_args(argv=None):
    parser = argparse.ArgumentParser(description="Load test one CodeSync room.")
    parser.add_argument("--base-url", default="http://localhost:5000", help="the backend (default %(default)s)")
    parser.add_argument("--origin", default="http://localhost:5173", help="an origin in CORS_ORIGINS")
    parser.add_argument("--users", type=int, default=ROOM_LIMIT, help="people in the room, 2-20 (default 20)")
    parser.add_argument("--edits", type=int, default=10, help="edits each person makes (default 10)")
    parser.add_argument("--gap", type=float, default=0.2, help="seconds between one person's edits (default 0.2)")
    parser.add_argument("--runs", type=int, default=10, help="people who press Run at the same time (default 10, 0 = skip)")
    parser.add_argument("--json", help="also save the report to this file")
    parser.add_argument("--keep-accounts", action="store_true", help="do not delete the load-test accounts at the end")
    return parser.parse_args(argv)


if __name__ == "__main__":
    sys.exit(asyncio.run(main(parse_args())))
