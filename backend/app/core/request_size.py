"""Feature 13a: refuses a Run request that is too big before it is loaded into memory.

The rest of it is still read (and thrown away), so the browser gets our message.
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
