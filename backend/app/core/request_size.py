"""Refuse oversized Run requests (Feature 13a).

The 50,000-character check in job_service only runs after FastAPI has parsed
the whole JSON body, so a 100 MB request would be loaded into memory first.
This middleware reads POST /api/jobs itself, keeps at most max_bytes of it,
and answers 413 when the body is bigger.

An oversized body is still read to the end, but thrown away chunk by chunk
instead of stored: answering before the client has finished sending makes
proxies (like Vite's dev proxy) report a broken connection (502) instead of
our message.
"""
import json

from app.services.execution_service import CODE_TOO_LARGE_MESSAGE, MAX_RUN_REQUEST_BYTES

RUN_PATH = "/api/jobs"


class RunRequestSizeLimit:
    def __init__(self, app, max_bytes: int = MAX_RUN_REQUEST_BYTES):
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope, receive, send):
        if not (
            scope["type"] == "http"
            and scope["method"] == "POST"
            and scope["path"].rstrip("/") == RUN_PATH
        ):
            await self.app(scope, receive, send)
            return

        length = dict(scope["headers"]).get(b"content-length")
        too_large = length is not None and (not length.isdigit() or int(length) > self.max_bytes)

        chunks, size = [], 0
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            body = message.get("body", b"")
            size += len(body)
            if size > self.max_bytes:
                too_large = True
            if not too_large:
                chunks.append(body)
            if not message.get("more_body", False):
                break

        if too_large:
            await self._refuse(send)
            return

        # hand the (small) body to the app as if it was read normally
        whole = b"".join(chunks)
        sent = False

        async def replay():
            nonlocal sent
            if sent:
                return await receive()  # later calls wait for a disconnect, as usual
            sent = True
            return {"type": "http.request", "body": whole, "more_body": False}

        await self.app(scope, replay, send)

    @staticmethod
    async def _refuse(send):
        body = json.dumps({"detail": CODE_TOO_LARGE_MESSAGE}).encode()
        await send(
            {
                "type": "http.response.start",
                "status": 413,
                "headers": [
                    (b"content-type", b"application/json"),
                    (b"content-length", str(len(body)).encode()),
                ],
            }
        )
        await send({"type": "http.response.body", "body": body})
