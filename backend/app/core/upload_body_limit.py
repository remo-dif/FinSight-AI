from tempfile import SpooledTemporaryFile

from starlette.concurrency import run_in_threadpool
from starlette.datastructures import Headers
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Message, Receive, Scope, Send


class UploadBodyLimitMiddleware:
    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if (
            scope["type"] != "http"
            or scope["method"] != "POST"
            or scope["path"].rstrip("/") != "/api/uploads"
        ):
            await self.app(scope, receive, send)
            return

        too_large = JSONResponse({"detail": "Upload request is too large"}, status_code=413)
        length = Headers(scope=scope).get("content-length", "")
        if length.isascii() and length.isdecimal():
            # Compare strings so even unusually long headers avoid integer conversion.
            length = length.lstrip("0") or "0"
            ceiling = str(self.max_bytes)
            if (len(length), length) > (len(ceiling), ceiling):
                await too_large(scope, receive, send)
                return

        # Bound actual bytes before invoking the multipart parser. Spooling keeps large
        # accepted bodies off the heap and closes the temporary file on every exit.
        with SpooledTemporaryFile(max_size=1024 * 1024) as body:
            remaining = 0
            while True:
                message = await receive()
                if message["type"] == "http.disconnect":
                    return
                chunk = message.get("body", b"")
                remaining += len(chunk)
                if remaining > self.max_bytes:
                    await too_large(scope, receive, send)
                    return
                if chunk:
                    await run_in_threadpool(body.write, chunk)
                if not message.get("more_body", False):
                    break
            await run_in_threadpool(body.seek, 0)
            replay_complete = False

            async def replay() -> Message:
                nonlocal remaining, replay_complete
                if replay_complete:
                    return await receive()
                chunk = await run_in_threadpool(body.read, 64 * 1024)
                remaining -= len(chunk)
                replay_complete = remaining == 0
                return {"type": "http.request", "body": chunk, "more_body": not replay_complete}

            await self.app(scope, replay, send)
