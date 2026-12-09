"""Tests for agent-run persistence and the durable event ledger."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
import app.models  # noqa: F401 - register all metadata
import app.agents.run_store as rs
from app.models.run import AgentRunStatus
from app.models.execution import AgentExecution, AgentExecutionEvent, ExecutionStatus


@pytest_asyncio.fixture
async def mem_db(monkeypatch):
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    monkeypatch.setattr(rs, "AsyncSessionLocal", async_sessionmaker(engine, expire_on_commit=False))
    yield
    await engine.dispose()


async def _latest_execution(conversation_id, user_id):
    async with rs.AsyncSessionLocal() as db:
        return (await db.execute(
            select(AgentExecution)
            .where(
                AgentExecution.conversation_id == uuid.UUID(str(conversation_id)),
                AgentExecution.user_id == uuid.UUID(str(user_id)),
            )
            .order_by(AgentExecution.started_at.desc(), AgentExecution.created_at.desc(),
                      AgentExecution.id.desc())
            .limit(1)
        )).scalar_one()


def test_slim_event_keeps_replay_fields_only():
    call = rs.slim_event({"event_type": "tool_call", "tool": "read_file",
                          "arguments": {"path": "/ws/a.py", "extra": "x" * 999}})
    assert call == {"type": "tool_call", "tool": "read_file", "target": "/ws/a.py"}
    result = rs.slim_event({"event_type": "tool_result", "tool": "apply_edit", "ok": True})
    assert result == {"type": "tool_result", "tool": "apply_edit", "ok": True}


async def test_run_lifecycle_persists_and_replays(mem_db):
    conv, user = str(uuid.uuid4()), str(uuid.uuid4())
    execution_id = await rs.start_run(conv, user, "do a thing")
    assert execution_id is not None
    run = await rs.get_run(conv)
    assert run is not None and run.status == AgentRunStatus.RUNNING and run.events == []

    await rs.append_event(conv, {"event_type": "tool_call", "tool": "read_file",
                                 "arguments": {"path": "/a"}})
    await rs.append_event(conv, {"event_type": "tool_result", "tool": "read_file", "ok": True})
    run = await rs.get_run(conv)
    assert [e["seq"] for e in run.events] == [0, 1]
    assert run.events[0]["type"] == "tool_call" and run.events[0]["target"] == "/a"
    assert run.events[1]["ok"] is True

    await rs.finish_run(conv, status="COMPLETED", final_text="done",
                        modified_files=["/a"], verification_passed=True)
    run = await rs.get_run(conv)
    assert run.status == AgentRunStatus.COMPLETED
    assert run.final_text == "done" and run.modified_files == ["/a"]
    assert run.verification_passed is True and run.completed_at is not None
    execution = await _latest_execution(conv, user)
    assert execution.status == ExecutionStatus.COMPLETED
    assert execution.completed_at is not None


async def test_start_run_preserves_previous_execution_history(mem_db):
    conv, user = str(uuid.uuid4()), str(uuid.uuid4())
    await rs.start_run(conv, user, "first")
    await rs.append_event(conv, {"event_type": "tool_call", "tool": "x"})
    first_execution = await _latest_execution(conv, user)
    await rs.finish_run(conv, status="FAILED", error="first generation interrupted")
    await rs.start_run(conv, user, "second")
    run = await rs.get_run(conv)
    second_execution = await _latest_execution(conv, user)

    assert run.events == [] and run.description == "second"
    assert run.status == AgentRunStatus.RUNNING
    assert second_execution.id != first_execution.id
    async with rs.AsyncSessionLocal() as db:
        old_events = (await db.execute(
            select(AgentExecutionEvent).where(
                AgentExecutionEvent.execution_id == first_execution.id
            )
        )).scalars().all()
    assert len(old_events) == 1


async def test_execution_ledger_is_append_only_idempotent_and_paginated(mem_db):
    conv, user = str(uuid.uuid4()), str(uuid.uuid4())
    await rs.start_run(conv, user, "durable run")
    execution = await _latest_execution(conv, user)

    event = {"event_type": "tool_call", "tool": "read_file",
             "arguments": {"path": "/src/a.py"}}
    first_sequence = await rs.append_event(conv, event, message_id="event-001")
    duplicate_sequence = await rs.append_event(conv, event, message_id="event-001")
    second_sequence = await rs.append_event(
        conv, {"event_type": "tool_result", "tool": "read_file", "ok": True},
        message_id="event-002",
    )
    assert first_sequence == duplicate_sequence == 1
    assert second_sequence == 2

    page_one = await rs.list_execution_events(conv, user, after_sequence=0, limit=1)
    page_two = await rs.list_execution_events(conv, user, after_sequence=1, limit=10)
    assert [item["sequence"] for item in page_one] == [1]
    assert [item["sequence"] for item in page_two] == [2]
    assert page_one[0]["message_id"] == "event-001"
    assert page_one[0]["target"] == "/src/a.py"
    assert page_two[0]["ok"] is True
    assert await rs.list_execution_events(conv, str(uuid.uuid4())) == []

    await rs.finish_run(conv, status="COMPLETED", final_text="first generation complete")
    await rs.start_run(conv, user, "next generation")
    latest = await _latest_execution(conv, user)
    assert latest.id != execution.id
    assert await rs.list_execution_events(conv, user) == []
    old_generation_page = await rs.get_execution_event_page(
        conv, user, after_sequence=0, limit=1, execution_id=execution.id,
    )
    assert old_generation_page is not None
    assert old_generation_page["execution_id"] == str(execution.id)
    assert old_generation_page["last_sequence"] == 2
    assert old_generation_page["has_more"] is True
    async with rs.AsyncSessionLocal() as db:
        old_events = (await db.execute(
            select(AgentExecutionEvent).where(
                AgentExecutionEvent.execution_id == execution.id
            ).order_by(AgentExecutionEvent.sequence.asc())
        )).scalars().all()
    assert [item.sequence for item in old_events] == [1, 2]


async def test_finish_run_updates_status_and_releases_device_lease(mem_db, monkeypatch):
    conv, user = str(uuid.uuid4()), str(uuid.uuid4())
    await rs.start_run(conv, user, "finish me")
    execution = await _latest_execution(conv, user)
    device_id = uuid.uuid4()
    execution.assigned_device_id = device_id
    execution.lease_token_hash = "a" * 64
    execution.lease_expires_at = datetime.now(timezone.utc) + timedelta(minutes=1)
    execution.assignment_message_id = "assignment-123"
    await _commit_execution(execution)

    sent = []

    async def fake_send(device, message):
        sent.append((device, message))

    from app.websocket.manager import connection_manager
    monkeypatch.setattr(connection_manager, "send_to_device", fake_send)

    await rs.finish_run(conv, status="FAILED", error="controlled failure")

    async with rs.AsyncSessionLocal() as db:
        persisted = await db.get(AgentExecution, execution.id)
    assert persisted.status == ExecutionStatus.FAILED
    assert persisted.completed_at is not None
    assert persisted.assigned_device_id is None
    assert persisted.lease_token_hash is None
    assert persisted.lease_expires_at is None
    assert sent[0][0] == str(device_id)
    assert sent[0][1]["type"] == "execution_release"
    assert sent[0][1]["execution_id"] == str(execution.id)


async def _commit_execution(execution):
    async with rs.AsyncSessionLocal() as db:
        row = await db.get(AgentExecution, execution.id)
        row.assigned_device_id = execution.assigned_device_id
        row.lease_token_hash = execution.lease_token_hash
        row.lease_expires_at = execution.lease_expires_at
        row.assignment_message_id = execution.assignment_message_id
        await db.commit()


async def test_bad_ids_are_ignored_without_db():
    await rs.start_run("not-a-uuid", "also-bad", "x")
    assert await rs.get_run("not-a-uuid") is None
