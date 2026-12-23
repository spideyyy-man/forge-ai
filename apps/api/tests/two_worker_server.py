"""Test-only worker process: the real app plus probe routes. Never imported by the app.

Usage: python two_worker_server.py <sync_dir>. Prints "PORT <n>" once the socket
is listening, and exits when stdin closes.
"""
import asyncio
import os
import socket
import sys
import threading
from pathlib import Path

import uvicorn

from app.agents import run_store
from app.main import app
from app.websocket.manager import connection_manager

SYNC_DIR = Path(sys.argv[1])
_disconnected: dict[str, asyncio.Event] = {}
_disconnect_user = connection_manager.disconnect_user


def _observed_disconnect(user_id, websocket=None):
    _disconnect_user(user_id, websocket=websocket)
    if user_id not in connection_manager.user_connections:
        _disconnected.setdefault(user_id, asyncio.Event()).set()


connection_manager.disconnect_user = _observed_disconnect


@app.get("/__test__/connected/{user_id}")
async def connected(user_id: str):
    return {"connected": user_id in connection_manager.user_connections}


@app.get("/__test__/await-disconnect/{user_id}")
async def await_disconnect(user_id: str):
    await asyncio.wait_for(_disconnected.setdefault(user_id, asyncio.Event()).wait(), 10)
    return {"connected": user_id in connection_manager.user_connections}


async def _append(body: dict, message_id: str):
    return await run_store.append_event(
        body["conversation_id"],
        {"event_type": "tool_call", "tool": "read_file", "tool_call_id": message_id,
         "arguments": {"path": message_id}},
        message_id=message_id,
        execution_id=body["execution_id"],
        strict=True,
    )


@app.post("/__test__/append")
async def append(body: dict):
    return {"sequences": [await _append(body, m) for m in body["message_ids"]]}


@app.post("/__test__/race")
async def race(body: dict):
    """Run one writer per batch concurrently, after both processes have arrived."""
    (SYNC_DIR / f"{body['round']}.{os.getpid()}").touch()
    async with asyncio.timeout(20):
        while len(list(SYNC_DIR.glob(f"{body['round']}.*"))) < 2:
            await asyncio.sleep(0.005)

    async def writer(batch):
        return [[m, await _append(body, m)] for m in batch]

    results = await asyncio.gather(*(writer(batch) for batch in body["batches"]))
    return {"results": [pair for batch in results for pair in batch]}


async def _serve():
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    sock.listen()
    server = uvicorn.Server(uvicorn.Config(app, log_level="warning", lifespan="off", access_log=False))

    def stop_on_stdin_eof():
        sys.stdin.read()
        server.should_exit = True

    threading.Thread(target=stop_on_stdin_eof, daemon=True).start()
    print(f"PORT {sock.getsockname()[1]}", flush=True)
    await server.serve(sockets=[sock])
    await run_store.AsyncSessionLocal.kw["bind"].dispose()


if __name__ == "__main__":
    asyncio.run(_serve())
