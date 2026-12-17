"""Optional FastAPI adapter. Run from examples/ with uvicorn webhook:app."""

import os
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from fastapi import FastAPI, Request, Response
from hello import bot

from lawra import Webhook

hook = Webhook(bot, os.environ["LAWRA_SIGNING_KEY"])


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncIterator[None]:
    async with bot:
        yield


app = FastAPI(lifespan=lifespan)


@app.post("/lawra")
async def receive(request: Request) -> Response:
    body = bytearray()
    async for chunk in request.stream():
        if len(body) + len(chunk) > 1024 * 1024:
            return Response(status_code=413)
        body.extend(chunk)
    status, headers = await hook.handle(request.headers, bytes(body))
    return Response(status_code=status, headers=headers)
