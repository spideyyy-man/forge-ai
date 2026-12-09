"""Tests for versioned execution assignments and renewable runtime leases."""
import asyncio
import uuid
from datetime import datetime, timedelta, timezone

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.main as main_mod
from app.core.database import Base, get_db
from app.agents.execution_leases import accept_execution_lease, renew_execution_lease
from app.agents.execution_recovery import interrupt_stale_workflows
from app.agents import run_store
from app.models.conversation import Conversation
from app.models.device import Device, DeviceStatus, DeviceType
from app.models.execution import AgentExecution, ExecutionStatus
from app.models.run import AgentRun, AgentRunStatus
from app.models.user import User
from app.websocket.manager import connection_manager


class FakeDeviceSocket:
    def __init__(self, fail=False):
        self.messages = []
        self.fail = fail

    async def send_json(self, message):
        if self.fail:
            raise RuntimeError("simulated socket failure")
        self.messages.append(message)


@pytest_asyncio.fixture
async def assignment_client():
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    async def override_get_db():
        async with session_factory() as session:
            yield session

    main_mod.app.dependency_overrides[get_db] = override_get_db
    try:
        async with AsyncClient(transport=ASGITransport(app=main_mod.app), base_url="http://test") as client:
            yield client, session_factory
    finally:
        main_mod.app.dependency_overrides.pop(get_db, None)
        await engine.dispose()


async def _auth(client, email, username):
    registered = await client.post("/api/auth/register", json={
        "email": email, "username": username, "password": "TestPassword123!"
    })
    assert registered.status_code in (201, 400), registered.text
    login = await client.post("/api/auth/login", json={
        "email": email, "password": "TestPassword123!"
    })
    assert login.status_code == 200, login.text
    return { "Authorization": f"Bearer {login.json()['access_token']}" }


@pytest.mark.asyncio
async def test_assignment_is_owner_scoped_and_delivered_over_versioned_protocol(assignment_client):
    client, session_factory = assignment_client
    owner_headers = await _auth(client, "lease-owner@example.com", "lease_owner")
    other_headers = await _auth(client, "lease-other@example.com", "lease_other")

    async with session_factory() as db:
        owner = (await db.execute(select(User).where(User.email == "lease-owner@example.com"))).scalar_one()
        conversation = Conversation(user_id=owner.id, title="Lease test")
        device = Device(
            user_id=owner.id,
            name="Owner workstation",
            device_type=DeviceType.WINDOWS,
            status=DeviceStatus.ACTIVE,
        )
        db.add_all([conversation, device])
        await db.flush()
        execution = AgentExecution(
            conversation_id=conversation.id,
            user_id=owner.id,
            status=ExecutionStatus.RUNNING,
            description="Run a controlled test",
            last_event_sequence=0,
            started_at=datetime.now(timezone.utc),
        )
        db.add(execution)
        await db.commit()
        execution_id, device_id = execution.id, device.id

    socket = FakeDeviceSocket()
    connection_manager.device_connections[str(device_id)] = socket
    try:
        hidden = await client.post(
            f"/api/executions/{execution_id}/assign",
            headers=other_headers,
            json={"device_id": str(device_id)},
        )
        assert hidden.status_code == 404

        assigned = await client.post(
            f"/api/executions/{execution_id}/assign",
            headers=owner_headers,
            json={"device_id": str(device_id), "lease_seconds": 90},
        )
        assert assigned.status_code == 200, assigned.text
        payload = assigned.json()
        assert payload["execution_id"] == str(execution_id)
        assert payload["device_id"] == str(device_id)
        assert payload["protocol_version"] == 1
        assert payload["lease_attempt"] == 1

        frame = socket.messages[-1]
        assert frame["type"] == "execution_assignment"
        assert frame["protocol_version"] == 1
        assert frame["execution_id"] == str(execution_id)
        assert len(frame["lease_token"]) >= 32

        duplicate = await client.post(
            f"/api/executions/{execution_id}/assign",
            headers=owner_headers,
            json={"device_id": str(device_id)},
        )
        assert duplicate.status_code == 409

        async with session_factory() as db:
            assert not await accept_execution_lease(
                db,
                execution_id=execution_id,
                device_id=uuid.uuid4(),
                lease_token=frame["lease_token"],
            )
            assert not await accept_execution_lease(
                db,
                execution_id=execution_id,
                device_id=device_id,
                lease_token="incorrect-token",
            )
            assert await accept_execution_lease(
                db,
                execution_id=execution_id,
                device_id=device_id,
                lease_token=frame["lease_token"],
            )
            renewed_until = await renew_execution_lease(
                db,
                execution_id=execution_id,
                device_id=device_id,
                lease_token=frame["lease_token"],
                lease_seconds=60,
            )
            assert renewed_until is not None
            row = await db.get(AgentExecution, execution_id)
            row.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            await db.commit()
            assert await renew_execution_lease(
                db,
                execution_id=execution_id,
                device_id=device_id,
                lease_token=frame["lease_token"],
            ) is None
    finally:
        connection_manager.device_connections.pop(str(device_id), None)


@pytest.mark.asyncio
async def test_expired_lease_can_be_reassigned_with_new_token(assignment_client):
    client, session_factory = assignment_client
    headers = await _auth(client, "lease-reclaim@example.com", "lease_reclaim")

    async with session_factory() as db:
        owner = (await db.execute(select(User).where(User.email == "lease-reclaim@example.com"))).scalar_one()
        conversation = Conversation(user_id=owner.id, title="Reclaim test")
        device = Device(
            user_id=owner.id, name="Reclaim workstation",
            device_type=DeviceType.WINDOWS, status=DeviceStatus.ACTIVE,
        )
        db.add_all([conversation, device])
        await db.flush()
        execution = AgentExecution(
            conversation_id=conversation.id, user_id=owner.id,
            status=ExecutionStatus.RUNNING, description="reclaim",
            last_event_sequence=0, started_at=datetime.now(timezone.utc),
        )
        db.add(execution)
        await db.commit()
        execution_id, device_id = execution.id, device.id

    socket = FakeDeviceSocket()
    connection_manager.device_connections[str(device_id)] = socket
    try:
        first = await client.post(
            f"/api/executions/{execution_id}/assign", headers=headers,
            json={"device_id": str(device_id)},
        )
        assert first.status_code == 200
        first_token = socket.messages[-1]["lease_token"]

        async with session_factory() as db:
            row = await db.get(AgentExecution, execution_id)
            row.lease_expires_at = datetime.now(timezone.utc) - timedelta(seconds=1)
            await db.commit()

        second = await client.post(
            f"/api/executions/{execution_id}/assign", headers=headers,
            json={"device_id": str(device_id)},
        )
        assert second.status_code == 200, second.text
        second_frame = socket.messages[-1]
        assert second_frame["lease_token"] != first_token
        assert second_frame["attempt"] == 2
    finally:
        connection_manager.device_connections.pop(str(device_id), None)


@pytest.mark.asyncio
async def test_assignment_requires_connected_non_revoked_owned_device(assignment_client):
    client, session_factory = assignment_client
    headers = await _auth(client, "lease-offline@example.com", "lease_offline")

    async with session_factory() as db:
        owner = (await db.execute(select(User).where(User.email == "lease-offline@example.com"))).scalar_one()
        conversation = Conversation(user_id=owner.id, title="Offline test")
        device = Device(
            user_id=owner.id, name="Offline workstation",
            device_type=DeviceType.WINDOWS, status=DeviceStatus.ACTIVE,
        )
        db.add_all([conversation, device])
        await db.flush()
        execution = AgentExecution(
            conversation_id=conversation.id, user_id=owner.id,
            status=ExecutionStatus.RUNNING, description="offline",
            last_event_sequence=0, started_at=datetime.now(timezone.utc),
        )
        db.add(execution)
        await db.commit()
        execution_id, device_id = execution.id, device.id

    response = await client.post(
        f"/api/executions/{execution_id}/assign", headers=headers,
        json={"device_id": str(device_id)},
    )
    assert response.status_code == 409



@pytest.mark.asyncio
async def test_failed_assignment_delivery_releases_lease(assignment_client):
    client, session_factory = assignment_client
    headers = await _auth(client, "lease-send-fail@example.com", "lease_send_fail")

    async with session_factory() as db:
        owner = (await db.execute(select(User).where(User.email == "lease-send-fail@example.com"))).scalar_one()
        conversation = Conversation(user_id=owner.id, title="Failed delivery")
        device = Device(
            user_id=owner.id, name="Unstable workstation",
            device_type=DeviceType.WINDOWS, status=DeviceStatus.ACTIVE,
        )
        db.add_all([conversation, device])
        await db.flush()
        execution = AgentExecution(
            conversation_id=conversation.id, user_id=owner.id,
            status=ExecutionStatus.RUNNING, description="send failure",
            last_event_sequence=0, started_at=datetime.now(timezone.utc),
        )
        db.add(execution)
        await db.commit()
        execution_id, device_id = execution.id, device.id

    connection_manager.device_connections[str(device_id)] = FakeDeviceSocket(fail=True)
    try:
        response = await client.post(
            f"/api/executions/{execution_id}/assign", headers=headers,
            json={"device_id": str(device_id)},
        )
        assert response.status_code == 503
        async with session_factory() as db:
            persisted = await db.get(AgentExecution, execution_id)
        assert persisted.assigned_device_id is None
        assert persisted.lease_token_hash is None
        assert persisted.lease_expires_at is None
    finally:
        connection_manager.device_connections.pop(str(device_id), None)



@pytest.mark.asyncio
async def test_workflow_auto_assigns_its_connected_device(assignment_client, monkeypatch):
    client, session_factory = assignment_client
    headers = await _auth(client, "lease-auto@example.com", "lease_auto")

    async with session_factory() as db:
        owner = (await db.execute(select(User).where(User.email == "lease-auto@example.com"))).scalar_one()
        conversation = Conversation(user_id=owner.id, title="Automatic lease")
        device = Device(
            user_id=owner.id, name="Workflow workstation",
            device_type=DeviceType.WINDOWS, status=DeviceStatus.ACTIVE,
        )
        db.add_all([conversation, device])
        await db.flush()
        execution = AgentExecution(
            conversation_id=conversation.id, user_id=owner.id,
            status=ExecutionStatus.RUNNING, description="automatic assignment",
            last_event_sequence=0, started_at=datetime.now(timezone.utc),
        )
        db.add(execution)
        await db.commit()
        execution_id, user_id, device_id = execution.id, owner.id, device.id

    socket = FakeDeviceSocket()
    connection_manager.device_connections[str(device_id)] = socket
    monkeypatch.setattr(run_store, "AsyncSessionLocal", session_factory)
    try:
        assigned = await run_store.assign_to_device(execution_id, user_id, device_id)
        assert assigned is True
        assert socket.messages[-1]["type"] == "execution_assignment"
        async with session_factory() as db:
            persisted = await db.get(AgentExecution, execution_id)
        assert persisted.assigned_device_id == device_id
        assert persisted.lease_expires_at is not None
        assert persisted.lease_token_hash is not None
    finally:
        connection_manager.device_connections.pop(str(device_id), None)


@pytest.mark.asyncio
async def test_expired_lease_recovery_is_owner_scoped_and_audited(assignment_client):
    client, session_factory = assignment_client
    headers = await _auth(client, "lease-recovery@example.com", "lease_recovery")
    other_headers = await _auth(client, "lease-recovery-other@example.com", "lease_recovery_other")
    async with session_factory() as db:
        owner = (await db.execute(select(User).where(User.email == "lease-recovery@example.com"))).scalar_one()
        conversation = Conversation(user_id=owner.id, title="Recovery")
        device = Device(user_id=owner.id, name="Recovery device", device_type=DeviceType.WINDOWS, status=DeviceStatus.ACTIVE)
        db.add_all([conversation, device])
        await db.flush()
        execution = AgentExecution(
            conversation_id=conversation.id, user_id=owner.id, status=ExecutionStatus.RUNNING,
            description="recover safely", last_event_sequence=0, started_at=datetime.now(timezone.utc),
            assigned_device_id=device.id, lease_token_hash="a" * 64,
            lease_expires_at=datetime.now(timezone.utc) - timedelta(seconds=5),
            assignment_message_id=str(uuid.uuid4()), accepted_at=datetime.now(timezone.utc),
            last_heartbeat_at=datetime.now(timezone.utc),
        )
        db.add(execution)
        await db.commit()
        execution_id, device_id = execution.id, device.id

    hidden = await client.post(f"/api/executions/{execution_id}/recover", headers=other_headers)
    assert hidden.status_code == 404
    recovered = await client.post(f"/api/executions/{execution_id}/recover", headers=headers)
    assert recovered.status_code == 200, recovered.text
    assert recovered.json()["ready_for_reassignment"] is True
    assert recovered.json()["previous_device_id"] == str(device_id)
    async with session_factory() as db:
        row = await db.get(AgentExecution, execution_id)
        assert row.status == ExecutionStatus.RUNNING
        assert row.assigned_device_id is None
        assert row.lease_token_hash is None
        assert row.lease_expires_at is None
        assert row.recovery_count == 1
        assert row.last_recovery_reason == "lease_expired"

    repeated = await client.post(f"/api/executions/{execution_id}/recover", headers=headers)
    assert repeated.status_code == 409


@pytest.mark.asyncio
async def test_recovery_does_not_touch_active_or_terminal_execution(assignment_client):
    client, session_factory = assignment_client
    headers = await _auth(client, "lease-no-recover@example.com", "lease_no_recover")
    async with session_factory() as db:
        owner = (await db.execute(select(User).where(User.email == "lease-no-recover@example.com"))).scalar_one()
        conversation = Conversation(user_id=owner.id, title="No recovery")
        db.add(conversation)
        await db.flush()
        running = AgentExecution(conversation_id=conversation.id, user_id=owner.id, status=ExecutionStatus.RUNNING, description="active", last_event_sequence=0, started_at=datetime.now(timezone.utc), lease_expires_at=datetime.now(timezone.utc) + timedelta(minutes=1), lease_token_hash="b" * 64)
        completed = AgentExecution(conversation_id=conversation.id, user_id=owner.id, status=ExecutionStatus.COMPLETED, description="done", last_event_sequence=0, started_at=datetime.now(timezone.utc), completed_at=datetime.now(timezone.utc), lease_expires_at=datetime.now(timezone.utc) - timedelta(minutes=1), lease_token_hash="c" * 64)
        db.add_all([running, completed])
        await db.commit()
        running_id, completed_id = running.id, completed.id
    active_response = await client.post(f"/api/executions/{running_id}/recover", headers=headers)
    terminal_response = await client.post(f"/api/executions/{completed_id}/recover", headers=headers)
    assert active_response.status_code == 409
    assert terminal_response.status_code == 409


@pytest.mark.asyncio
async def test_stale_workflow_is_interrupted_and_ambiguous_tool_is_flagged(assignment_client):
    _, session_factory = assignment_client
    async with session_factory() as db:
        owner = User(email="workflow-supervision@example.com", username="workflow_supervision", hashed_password="x", is_verified=True)
        db.add(owner)
        await db.flush()
        conversation = Conversation(user_id=owner.id, title="Supervision")
        db.add(conversation)
        await db.flush()
        stale = datetime.now(timezone.utc) - timedelta(minutes=4)
        execution = AgentExecution(
            conversation_id=conversation.id, user_id=owner.id,
            status=ExecutionStatus.RUNNING, description="crashed during tool",
            last_event_sequence=1, started_at=stale, workflow_heartbeat_at=stale,
            workflow_phase="TOOL_EXECUTION", workflow_instance_id="dead-worker",
            in_flight_tool_call_id="tool-call-123", last_checkpoint_id="checkpoint-abc",
        )
        run = AgentRun(
            conversation_id=conversation.id, user_id=owner.id,
            status=AgentRunStatus.RUNNING, description="crashed during tool",
            events=[], modified_files=[], executed_commands=[], started_at=stale,
        )
        db.add_all([execution, run])
        await db.commit()
        execution_id = execution.id

        interrupted = await interrupt_stale_workflows(db, stale_after_seconds=90)
        assert len(interrupted) == 1
        assert interrupted[0]["resume_safety"] == "REVIEW_REQUIRED"
        assert interrupted[0]["ambiguous_tool_call"] is True

        persisted = await db.get(AgentExecution, execution_id)
        await db.refresh(persisted)
        persisted_run = (await db.execute(select(AgentRun).where(AgentRun.conversation_id == conversation.id))).scalar_one()
        await db.refresh(persisted_run)
        assert persisted.status == ExecutionStatus.INTERRUPTED
        assert persisted.resume_safety == "REVIEW_REQUIRED"
        assert persisted.last_checkpoint_id == "checkpoint-abc"
        assert persisted.in_flight_tool_call_id == "tool-call-123"
        assert persisted_run.status == AgentRunStatus.FAILED
        assert await interrupt_stale_workflows(db, stale_after_seconds=90) == []


@pytest.mark.asyncio
async def test_stale_workflow_without_inflight_tool_gets_inspection_only(assignment_client):
    _, session_factory = assignment_client
    async with session_factory() as db:
        owner = User(email="workflow-inspect@example.com", username="workflow_inspect", hashed_password="x", is_verified=True)
        db.add(owner)
        await db.flush()
        conversation = Conversation(user_id=owner.id, title="Inspection recovery")
        db.add(conversation)
        await db.flush()
        stale = datetime.now(timezone.utc) - timedelta(minutes=3)
        execution = AgentExecution(
            conversation_id=conversation.id, user_id=owner.id,
            status=ExecutionStatus.RUNNING, description="idle between nodes",
            last_event_sequence=0, started_at=stale, workflow_heartbeat_at=stale,
            last_checkpoint_id="checkpoint-safe-before-writes",
        )
        db.add(execution)
        await db.commit()
        result = await interrupt_stale_workflows(db, stale_after_seconds=90)
        assert len(result) == 1
        assert result[0]["resume_safety"] == "CHECKPOINT_INSPECTION_REQUIRED"


@pytest.mark.asyncio
async def test_event_ledger_tracks_inflight_tool_and_prewrite_checkpoint(assignment_client, monkeypatch):
    _, session_factory = assignment_client
    async with session_factory() as db:
        owner = User(email="workflow-events@example.com", username="workflow_events", hashed_password="x", is_verified=True)
        db.add(owner)
        await db.flush()
        conversation = Conversation(user_id=owner.id, title="Event tracking")
        db.add(conversation)
        await db.flush()
        execution = AgentExecution(
            conversation_id=conversation.id, user_id=owner.id,
            status=ExecutionStatus.RUNNING, description="event tracking",
            last_event_sequence=0, started_at=datetime.now(timezone.utc),
        )
        run = AgentRun(
            conversation_id=conversation.id, user_id=owner.id, status=AgentRunStatus.RUNNING,
            description="event tracking", events=[], modified_files=[], executed_commands=[],
        )
        db.add_all([execution, run])
        await db.commit()
        execution_id, conversation_id = execution.id, conversation.id

    monkeypatch.setattr(run_store, "AsyncSessionLocal", session_factory)
    await run_store.append_event(conversation_id, {
        "event_type": "tool_call", "tool": "apply_edit", "tool_call_id": "call-77",
        "arguments": {"path": "src/main.py"},
    }, message_id="event-call-77")
    async with session_factory() as db:
        row = await db.get(AgentExecution, execution_id)
        await db.refresh(row)
        assert row.in_flight_tool_call_id == "call-77"
        assert row.workflow_phase == "TOOL_EXECUTION"

    await run_store.append_event(conversation_id, {
        "event_type": "checkpoint_created", "checkpoint_id": "git-checkpoint-77",
    }, message_id="event-checkpoint-77")
    await run_store.append_event(conversation_id, {
        "event_type": "tool_result", "tool": "apply_edit", "tool_call_id": "call-77", "ok": True,
    }, message_id="event-result-77")
    async with session_factory() as db:
        row = await db.get(AgentExecution, execution_id)
        await db.refresh(row)
        assert row.in_flight_tool_call_id is None
        assert row.last_checkpoint_id == "git-checkpoint-77"


@pytest.mark.asyncio
async def test_fresh_workflow_heartbeat_prevents_false_interruption(assignment_client):
    _, session_factory = assignment_client
    async with session_factory() as db:
        owner = User(email="workflow-live@example.com", username="workflow_live", hashed_password="x", is_verified=True)
        db.add(owner)
        await db.flush()
        conversation = Conversation(user_id=owner.id, title="Still alive")
        db.add(conversation)
        await db.flush()
        execution = AgentExecution(
            conversation_id=conversation.id, user_id=owner.id,
            status=ExecutionStatus.RUNNING, description="long-running model call",
            last_event_sequence=0, started_at=datetime.now(timezone.utc) - timedelta(minutes=20),
            workflow_heartbeat_at=datetime.now(timezone.utc), workflow_instance_id="live-worker",
        )
        db.add(execution)
        await db.commit()
        assert await interrupt_stale_workflows(db, stale_after_seconds=90) == []
        await db.refresh(execution)
        assert execution.status == ExecutionStatus.RUNNING


@pytest.mark.asyncio
async def test_superseded_execution_cannot_append_events_or_finish_new_generation(assignment_client, monkeypatch):
    _, session_factory = assignment_client
    async with session_factory() as db:
        owner = User(email="workflow-fence@example.com", username="workflow_fence", hashed_password="x", is_verified=True)
        db.add(owner)
        await db.flush()
        conversation = Conversation(user_id=owner.id, title="Generation fencing")
        db.add(conversation)
        await db.flush()
        now = datetime.now(timezone.utc)
        old = AgentExecution(
            conversation_id=conversation.id, user_id=owner.id, status=ExecutionStatus.INTERRUPTED,
            description="old worker", last_event_sequence=1, started_at=now - timedelta(minutes=5),
        )
        current = AgentExecution(
            conversation_id=conversation.id, user_id=owner.id, status=ExecutionStatus.RUNNING,
            description="new worker", last_event_sequence=0, started_at=now,
            workflow_heartbeat_at=now,
        )
        run = AgentRun(
            conversation_id=conversation.id, user_id=owner.id, status=AgentRunStatus.RUNNING,
            description="new worker", events=[], modified_files=[], executed_commands=[], started_at=now,
        )
        db.add_all([old, current, run])
        await db.commit()
        old_id, current_id, conversation_id = old.id, current.id, conversation.id

    monkeypatch.setattr(run_store, "AsyncSessionLocal", session_factory)
    with pytest.raises(RuntimeError, match="no longer active"):
        await run_store.append_event(
            conversation_id, {"event_type": "tool_call", "tool": "apply_edit", "tool_call_id": "stale-call"},
            execution_id=old_id, strict=True,
        )
    await run_store.finish_run(
        conversation_id, status="FAILED", error="stale worker failure", execution_id=old_id,
    )
    async with session_factory() as db:
        current_row = await db.get(AgentExecution, current_id)
        current_run = (await db.execute(select(AgentRun).where(AgentRun.conversation_id == conversation_id))).scalar_one()
        assert current_row.status == ExecutionStatus.RUNNING
        assert current_row.last_event_sequence == 0
        assert current_run.status == AgentRunStatus.RUNNING
        assert current_run.error is None


@pytest.mark.asyncio
async def test_only_one_running_execution_generation_can_be_claimed_per_conversation(tmp_path):
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'single-active.db'}")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    try:
        async with session_factory() as db:
            owner = User(email="single-active@example.com", username="single_active", hashed_password="unused", is_verified=True)
            db.add(owner)
            await db.flush()
            conversation = Conversation(user_id=owner.id, title="Single active generation")
            db.add(conversation)
            await db.commit()
            conversation_id, user_id = conversation.id, owner.id

        original_factory = run_store.AsyncSessionLocal
        run_store.AsyncSessionLocal = session_factory
        try:
            results = await asyncio.gather(
                run_store.start_run(conversation_id, user_id, "first claimant"),
                run_store.start_run(conversation_id, user_id, "second claimant"),
            )
        finally:
            run_store.AsyncSessionLocal = original_factory
        assert sum(result is not None for result in results) == 1
        async with session_factory() as db:
            active = (await db.execute(
                select(AgentExecution).where(
                    AgentExecution.conversation_id == conversation_id,
                    AgentExecution.status == ExecutionStatus.RUNNING,
                )
            )).scalars().all()
        assert len(active) == 1
    finally:
        await engine.dispose()


@pytest.mark.asyncio
async def test_conversation_run_exposes_secret_free_recovery_assessment(assignment_client, monkeypatch):
    client, session_factory = assignment_client
    monkeypatch.setattr(run_store, "AsyncSessionLocal", session_factory)
    headers = await _auth(client, "assessment@example.com", "assessment_user")
    async with session_factory() as db:
        owner = (await db.execute(select(User).where(User.email == "assessment@example.com"))).scalar_one()
        conversation = Conversation(user_id=owner.id, title="Assessment")
        db.add(conversation)
        await db.flush()
        now = datetime.now(timezone.utc)
        execution = AgentExecution(
            conversation_id=conversation.id, user_id=owner.id, status=ExecutionStatus.INTERRUPTED,
            description="ambiguous operation", last_event_sequence=2, started_at=now - timedelta(minutes=4),
            completed_at=now, workflow_phase="INTERRUPTED", workflow_interrupted_at=now,
            resume_safety="REVIEW_REQUIRED", last_checkpoint_id="git-cp-123",
            in_flight_tool_call_id="tool-call-secret-id", last_recovery_reason="workflow_heartbeat_expired",
        )
        run = AgentRun(
            conversation_id=conversation.id, user_id=owner.id, status=AgentRunStatus.FAILED,
            description="ambiguous operation", events=[], modified_files=[], executed_commands=[],
            started_at=now - timedelta(minutes=4), completed_at=now,
        )
        db.add_all([execution, run])
        await db.commit()
        conversation_id = conversation.id

    response = await client.get(f"/api/conversations/{conversation_id}/run", headers=headers)
    assert response.status_code == 200, response.text
    assessment = response.json()["recovery_assessment"]
    assert assessment["execution_status"] == "INTERRUPTED"
    assert assessment["resume_safety"] == "REVIEW_REQUIRED"
    assert assessment["ambiguous_in_flight_tool_call"] is True
    assert assessment["last_checkpoint_id"] == "git-cp-123"
    assert "lease_token" not in str(assessment)


@pytest.mark.asyncio
async def test_ambiguous_tool_resume_requires_server_side_acknowledgement(assignment_client, monkeypatch):
    client, session_factory = assignment_client
    headers = await _auth(client, "resume-ack@example.com", "resume_ack")
    monkeypatch.setattr(run_store, "AsyncSessionLocal", session_factory)

    async def fake_workflow(*args, **kwargs):
        return None

    import app.api.conversations as conversations_mod
    monkeypatch.setattr(conversations_mod, "run_agent_workflow", fake_workflow)
    async with session_factory() as db:
        owner = (await db.execute(select(User).where(User.email == "resume-ack@example.com"))).scalar_one()
        conversation = Conversation(user_id=owner.id, title="Ambiguous resume")
        db.add(conversation)
        await db.flush()
        now = datetime.now(timezone.utc)
        execution = AgentExecution(
            conversation_id=conversation.id, user_id=owner.id, status=ExecutionStatus.INTERRUPTED,
            description="possibly interrupted command", last_event_sequence=1, started_at=now - timedelta(minutes=3),
            completed_at=now, resume_safety="REVIEW_REQUIRED", in_flight_tool_call_id="call-ambiguous",
        )
        run = AgentRun(
            conversation_id=conversation.id, user_id=owner.id, status=AgentRunStatus.FAILED,
            description="possibly interrupted command", events=[], modified_files=[], executed_commands=[],
            started_at=now - timedelta(minutes=3), completed_at=now,
        )
        db.add_all([execution, run])
        await db.commit()
        conversation_id = conversation.id

    rejected = await client.post(f"/api/conversations/{conversation_id}/resume", headers=headers)
    assert rejected.status_code == 409
    assert "explicitly acknowledge" in rejected.json()["detail"]

    accepted = await client.post(
        f"/api/conversations/{conversation_id}/resume", headers=headers,
        json={"acknowledge_ambiguous_side_effect": True},
    )
    assert accepted.status_code == 202, accepted.text
    async with session_factory() as db:
        active = (await db.execute(
            select(AgentExecution).where(
                AgentExecution.conversation_id == conversation_id,
                AgentExecution.status == ExecutionStatus.RUNNING,
            )
        )).scalars().all()
    assert len(active) == 1
    from app.models.conversation import Message
    async with session_factory() as db:
        resume_message = (await db.execute(
            select(Message).where(Message.conversation_id == conversation_id).order_by(Message.created_at.desc()).limit(1)
        )).scalar_one()
    assert "acknowledge that the previous in-flight operation may have partially completed" in resume_message.content



@pytest.mark.asyncio
async def test_execution_event_endpoint_pins_generation_and_recovers_cursor(assignment_client, monkeypatch):
    client, session_factory = assignment_client
    owner_headers = await _auth(client, "event-cursor-owner@example.com", "event_cursor_owner")
    stranger_headers = await _auth(client, "event-cursor-stranger@example.com", "event_cursor_stranger")
    monkeypatch.setattr(run_store, "AsyncSessionLocal", session_factory)

    async with session_factory() as db:
        owner = (await db.execute(
            select(User).where(User.email == "event-cursor-owner@example.com")
        )).scalar_one()
        conversation = Conversation(user_id=owner.id, title="Cursor replay")
        db.add(conversation)
        await db.commit()
        conversation_id, user_id = conversation.id, owner.id

    execution_id = await run_store.start_run(conversation_id, user_id, "cursor replay")
    assert execution_id
    await run_store.append_event(
        conversation_id,
        {"event_type": "tool_call", "tool": "read_file", "tool_call_id": "call-1", "arguments": {"path": "a.py"}},
        message_id="cursor-event-1",
        execution_id=execution_id,
    )
    await run_store.append_event(
        conversation_id,
        {"event_type": "tool_result", "tool": "read_file", "tool_call_id": "call-1", "ok": True},
        message_id="cursor-event-2",
        execution_id=execution_id,
    )

    first = await client.get(
        f"/api/conversations/{conversation_id}/run/events?after_sequence=0&limit=1",
        headers=owner_headers,
    )
    assert first.status_code == 200, first.text
    first_body = first.json()
    assert first_body["execution_id"] == execution_id
    assert first_body["last_sequence"] == 2
    assert first_body["events"][0]["sequence"] == 1
    assert first_body["has_more"] is True

    second = await client.get(
        f"/api/conversations/{conversation_id}/run/events?after_sequence=1&limit=10&execution_id={execution_id}",
        headers=owner_headers,
    )
    assert second.status_code == 200, second.text
    assert [event["sequence"] for event in second.json()["events"]] == [2]
    assert second.json()["has_more"] is False

    hidden = await client.get(
        f"/api/conversations/{conversation_id}/run/events?after_sequence=0",
        headers=stranger_headers,
    )
    assert hidden.status_code == 404

    reset = await client.get(
        f"/api/conversations/{conversation_id}/run/events?after_sequence=99&limit=1",
        headers=owner_headers,
    )
    assert reset.status_code == 200, reset.text
    assert reset.json()["cursor_reset"] is True
    assert reset.json()["events"][0]["sequence"] == 1
