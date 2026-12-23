"""Two real uvicorn processes sharing one SQLite file (not a PostgreSQL proof)."""

import json
import os
import secrets
import subprocess
import sys
import threading
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path

import httpx
import pytest
from sqlalchemy import create_engine, select
from sqlalchemy.orm import Session
from websockets.sync.client import connect

import app.models  # noqa: F401 - register all metadata
from app.core.config import settings
from app.core.database import Base
from app.core.security import create_access_token
from app.models.conversation import Conversation
from app.models.execution import AgentExecution, ExecutionStatus
from app.models.run import AgentRun, AgentRunStatus
from app.models.user import User

API_ROOT = Path(__file__).resolve().parent.parent
SERVER = Path(__file__).with_name("two_worker_server.py")


def _start_worker(cwd: Path, env: dict):
    log = open(cwd / f"worker-{uuid.uuid4().hex}.log", "w+", encoding="utf-8")
    process = subprocess.Popen(
        [sys.executable, str(SERVER), str(cwd)],
        cwd=cwd,  # outside apps/api so the developer .env is never read
        env=env,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=log,
        text=True,
    )
    watchdog = threading.Timer(90, process.kill)
    watchdog.start()
    line = process.stdout.readline()
    watchdog.cancel()
    if not line.startswith("PORT "):
        process.kill()
        process.wait()
        log.seek(0)
        pytest.fail(f"Worker failed to start:\n{log.read()[-4000:]}")
    return process, log, f"127.0.0.1:{line.split()[1]}"


def _stop_worker(process, log):
    try:
        process.stdin.close()
        process.wait(timeout=15)
    except subprocess.TimeoutExpired:
        process.kill()
        process.wait()
    finally:
        process.stdout.close()
        log.close()


def test_two_worker_processes_share_the_durable_event_ledger(tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
    database = tmp_path / "two-workers.sqlite3"
    # Workers and this process must sign/verify with the same throwaway secret.
    monkeypatch.setattr(settings, "SECRET_KEY", secrets.token_urlsafe(48))
    env = {
        **os.environ,
        "DATABASE_URL": f"sqlite+aiosqlite:///{database.as_posix()}",
        "SECRET_KEY": settings.SECRET_KEY,
        "DEBUG": "false",
        "ENVIRONMENT": "test",
        "PYTHONPATH": str(API_ROOT),
    }
    user_id, conversation_id, execution_id = uuid.uuid4(), uuid.uuid4(), uuid.uuid4()
    engine = create_engine(f"sqlite:///{database.as_posix()}")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        db.add(User(id=user_id, email="two-workers@example.test", username="two_workers",
                    hashed_password="unused", is_active=True, is_verified=True))
        db.flush()
        db.add(Conversation(id=conversation_id, user_id=user_id, title="Two workers"))
        db.flush()
        db.add(AgentExecution(id=execution_id, conversation_id=conversation_id, user_id=user_id,
                              status=ExecutionStatus.RUNNING, last_event_sequence=0,
                              started_at=datetime.now(timezone.utc)))
        db.add(AgentRun(conversation_id=conversation_id, user_id=user_id,
                        status=AgentRunStatus.RUNNING, events=[]))
        db.commit()

    token = create_access_token(subject=str(user_id))
    headers = {"Authorization": f"Bearer {token}"}
    target = {"conversation_id": str(conversation_id), "execution_id": str(execution_id)}
    workers = []
    dropped = None
    try:
        workers.append(_start_worker(tmp_path, env))
        workers.append(_start_worker(tmp_path, env))
        assert workers[0][0].pid != workers[1][0].pid
        (_, _, host_a), (_, _, host_b) = workers
        with httpx.Client(base_url=f"http://{host_a}", timeout=60) as a, \
                httpx.Client(base_url=f"http://{host_b}", timeout=60) as b:

            def append(worker, *message_ids):
                response = worker.post("/__test__/append", json={**target, "message_ids": message_ids})
                assert response.status_code == 200, response.text
                return response.json()["sequences"]

            def open_socket(host):
                ws = connect(f"ws://{host}/ws/user/{user_id}", open_timeout=20)
                ws.send(json.dumps({"type": "auth", "token": token}))
                assert json.loads(ws.recv(timeout=20))["type"] == "auth_success"
                return ws

            def replay(worker, after, limit):
                events = []
                while True:
                    response = worker.get(
                        f"/api/conversations/{conversation_id}/run/events",
                        params={"after_sequence": after, "limit": limit, "execution_id": str(execution_id)},
                        headers=headers,
                    )
                    assert response.status_code == 200, response.text
                    page = response.json()
                    events += page["events"]
                    after = page["next_after_sequence"]
                    if not page["has_more"]:
                        return events, page["last_sequence"]

            # Online on A with one persisted event, then drop TCP with no close frame.
            dropped = open_socket(host_a)
            assert a.get(f"/__test__/connected/{user_id}").json() == {"connected": True}
            assert b.get(f"/__test__/connected/{user_id}").json() == {"connected": False}
            assert append(a, "seen") == [1]
            dropped.close_socket()
            assert a.get(f"/__test__/await-disconnect/{user_id}").json() == {"connected": False}

            # Persisted while offline, by both processes, including cross-worker retries.
            assert append(a, "offline-a") == [2]
            assert append(b, "offline-b") == [3]
            assert append(b, "offline-a", "seen") == [2, 1]
            assert append(a, "offline-b") == [3]

            # Race: 8 writers in 2 processes, unique ids plus ids both processes submit.
            def race(worker, name):
                batches = [[f"{name}-{w}-{i}" for i in range(8)] for w in range(3)]
                batches.append([f"shared-{i}" for i in range(8)])
                response = worker.post("/__test__/race", json={**target, "round": "r1", "batches": batches})
                assert response.status_code == 200, f"{response.text}"
                return dict(response.json()["results"])

            with ThreadPoolExecutor(2) as pool:
                from_a, from_b = pool.map(race, (a, b), ("a", "b"))
            shared = {key for key in from_a if key.startswith("shared-")}
            assert len(shared) == 8
            assert {key: from_a[key] for key in shared} == {key: from_b[key] for key in shared}
            sequences = {**from_a, **from_b}
            assert sorted(sequences.values()) == list(range(4, 4 + len(sequences)))
            total = 3 + len(sequences)

            # Reconnect through the other worker and replay everything missed, paged.
            with open_socket(host_b):
                assert b.get(f"/__test__/connected/{user_id}").json() == {"connected": True}
                events, last = replay(b, 1, 7)
            assert last == total
            assert [event["sequence"] for event in events] == list(range(2, total + 1))
            expected = {"offline-a": 2, "offline-b": 3, **sequences}
            assert {event["message_id"]: event["sequence"] for event in events} == expected

        # The compatibility snapshot must not lose entries to concurrent writers.
        with Session(engine) as db:
            row = db.execute(select(AgentRun)).scalar_one()
            assert sorted(item["seq"] for item in row.events) == list(range(total))
    finally:
        if dropped is not None:
            dropped.close_socket()
        for process, log, _ in workers:
            _stop_worker(process, log)
        engine.dispose()
    assert all(process.returncode == 0 for process, _, _ in workers)
    database.unlink()  # fails on Windows if any process still holds the file
