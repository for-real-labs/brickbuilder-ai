"""Keep Railway's HTTP health check alive while the retiring worker finishes builds."""
import asyncio
import logging

import uvicorn
from starlette.responses import PlainTextResponse

from .utils.generation_tasks import DRAIN_SECONDS, drain_generation_tasks

logger = logging.getLogger("uvicorn.error")


class BuildServer(uvicorn.Server):
    def __init__(self, app, **options):
        self.app = app
        self.retiring = False
        super().__init__(uvicorn.Config(self.dispatch, interface="asgi3", proxy_headers=False, **options))

    async def dispatch(self, scope, receive, send):
        if self.retiring and scope["type"] == "http":
            if scope["method"] == "GET" and scope["path"] == "/":
                response = PlainTextResponse("Draining builds")
            else:
                response = PlainTextResponse("Server retiring", 503, headers={"Retry-After": "1"})
            await response(scope, receive, send)
        elif self.retiring and scope["type"] == "websocket":
            await send({"type": "websocket.close", "code": 1012})
        else:
            await self.app(scope, receive, send)

    async def shutdown(self, sockets=None):
        # Uvicorn normally closes the listener before the ASGI lifespan shutdown.
        # Keep it open until even requests still preparing a job have finished.
        self.retiring = True
        loop = asyncio.get_running_loop()
        started = loop.time()
        deadline = started + DRAIN_SECONDS
        requests = set(self.server_state.tasks)
        logger.info("Retiring worker with %d in-flight requests", len(requests))
        if requests:
            await asyncio.wait(requests, timeout=DRAIN_SECONDS)
        await drain_generation_tasks(timeout=max(0, deadline - loop.time()))
        self.app.state.generation_drain_attempted = True
        logger.info("Closing listener after %.1fs of shutdown", loop.time() - started)
        await super().shutdown(sockets)


if __name__ == "__main__":
    import os

    from .api import app

    BuildServer(app, host="0.0.0.0", port=int(os.getenv("PORT", "8000")),
                timeout_graceful_shutdown=10).run()
