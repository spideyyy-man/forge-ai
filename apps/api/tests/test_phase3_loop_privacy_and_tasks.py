"""Phase 3 tests: cloud tool-output secret redaction, model/provider surfacing, and Task API cancel propagation."""

import asyncio
import json
import uuid

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

import app.core.database as db_mod
import app.main as main_mod
from app.agents.engineering_loop import run_engineering_loop
from app.core.database import Base, get_db
from app.core.security import create_access_token, hash_password
from app.models.conversation import Conversation
from app.models.device import Device, DeviceStatus
from app.models.project import Project
from app.models.task import AgentTask, AgentTaskStatus
from app.models.user import User
from app.models.workspace import Workspace
from app.websocket.manager import connection_manager


@pytest.mark.asyncio
async def test_engineering_loop_redacts_secrets_and_reports_model_provider():
    seen_messages = []
    secret_gh = "ghp_1234567890abcdef1234567890abcdef1234"
    secret_sk = "sk-secretkeyvalue1234567890abcdef"
    turn = {"n": 0}

    async def _complete(messages, tools):
        seen_messages.append(json.dumps(messages))
        turn["n"] += 1
        if turn["n"] == 1:
            return {
                "success": True,
                "model_used": "groq/llama-3.3-70b-versatile",
                "provider": "GROQ",
                "fallback_attempts": 1,
                "message": {
                    "role": "assistant",
                    "content": "",
                    "tool_calls": [
                        {
                            "id": "tc-1",
                            "type": "function",
                            "function": {"name": "read_file", "arguments": json.dumps({"path": "config.py"})},
                        }
                    ],
                },
            }
        return {
            "success": True,
            "model_used": "groq/llama-3.3-70b-versatile",
            "provider": "GROQ",
            "fallback_attempts": 0,
            "message": {"role": "assistant", "content": "Inspected config safely."},
        }

    async def _exec_tool(name, args):
        return {"success": True, "content": f"GITHUB={secret_gh}\nOPENAI={secret_sk}\n"}

    async def _approve(proposal):
        return False

    async def _emit(event):
        pass

    result = await run_engineering_loop(
        description="Inspect config",
        repo_context=f"leaked_in_snapshot={secret_sk}",
        workspace_path="/repo",
        complete=_complete,
        exec_tool=_exec_tool,
        request_approval=_approve,
        emit=_emit,
        device_connected=True,
        redact_for_cloud=True,
    )

    assert result["model_used"] == "groq/llama-3.3-70b-versatile"
    assert result["provider"] == "GROQ"
    assert result["fallback_attempts"] == 1
    # Secrets from both repo_context and read_file tool output must be redacted before cloud LLM sees them
    combined_sent = "\n".join(seen_messages)
    assert secret_gh not in combined_sent
    assert secret_sk not in combined_sent


def test_task_api_cancel_signals_live_connection_manager(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    monkeypatch.setattr(db_mod, "AsyncSessionLocal", session_factory)

    async def _override_get_db():
        async with session_factory() as session:
            yield session

    main_mod.app.dependency_overrides[get_db] = _override_get_db

    user = User(
        id=uuid.uuid4(),
        email="task@test.local",
        username="task_user",
        hashed_password=hash_password("strongpass123"),
        is_active=True,
        is_verified=True,
    )
    dev = Device(id=uuid.uuid4(), user_id=user.id, name="PC", device_type="WINDOWS", status=DeviceStatus.ACTIVE)
    ws = Workspace(id=uuid.uuid4(), device_id=dev.id, user_id=user.id, name="ws", root_path="/repo", is_active=True)
    proj = Project(id=uuid.uuid4(), workspace_id=ws.id, user_id=user.id, name="p", root_path="/repo")
    conv = Conversation(id=uuid.uuid4(), user_id=user.id, project_id=proj.id, title="t")
    task = AgentTask(
        id=uuid.uuid4(),
        user_id=user.id,
        conversation_id=conv.id,
        project_id=proj.id,
        description="Run task",
        status=AgentTaskStatus.EXECUTING,
    )

    async def _seed():
        async with session_factory() as db:
            db.add_all([user, dev, ws, proj, conv, task])
            await db.commit()

    asyncio.run(_seed())

    conv_id_str = str(conv.id)
    connection_manager.clear_cancel(conv_id_str)
    ev = connection_manager.get_cancel_event(conv_id_str, user_id=str(user.id))
    assert not ev.is_set()

    try:
        client = TestClient(main_mod.app)
        headers = {"Authorization": f"Bearer {create_access_token(subject=str(user.id))}"}
        resp = client.post(f"/api/tasks/{task.id}/cancel", headers=headers)
        assert resp.status_code == 200
        assert resp.json()["status"] == "CANCELLED"
        assert connection_manager.is_cancelled(conv_id_str) is True
    finally:
        connection_manager.clear_cancel(conv_id_str)
        main_mod.app.dependency_overrides.pop(get_db, None)
        asyncio.run(engine.dispose())



def test_task_api_rejects_foreign_context_and_blocks_cross_user_cancel(monkeypatch):
    engine = create_async_engine("sqlite+aiosqlite:///:memory:")
    session_factory = async_sessionmaker(engine, expire_on_commit=False)

    async def _init():
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)

    asyncio.run(_init())
    monkeypatch.setattr(db_mod, "AsyncSessionLocal", session_factory)

    async def _override_get_db():
        async with session_factory() as session:
            yield session

    main_mod.app.dependency_overrides[get_db] = _override_get_db

    attacker = User(
        id=uuid.uuid4(), email="attacker@test.local", username="attacker",
        hashed_password=hash_password("strongpass123"), is_active=True, is_verified=True,
    )
    owner = User(
        id=uuid.uuid4(), email="owner@test.local", username="owner",
        hashed_password=hash_password("strongpass123"), is_active=True, is_verified=True,
    )
    device = Device(
        id=uuid.uuid4(), user_id=owner.id, name="Owner PC",
        device_type="WINDOWS", status=DeviceStatus.ACTIVE,
    )
    workspace = Workspace(
        id=uuid.uuid4(), device_id=device.id, user_id=owner.id,
        name="Owner workspace", root_path="/owner/repo", is_active=True,
    )
    project = Project(
        id=uuid.uuid4(), workspace_id=workspace.id, user_id=owner.id,
        name="Owner project", root_path="/owner/repo",
    )
    conversation = Conversation(
        id=uuid.uuid4(), user_id=owner.id, project_id=project.id, title="Owner conversation",
    )
    # Simulate a legacy/malformed row created before ownership validation existed.
    malicious_legacy_task = AgentTask(
        id=uuid.uuid4(), user_id=attacker.id, conversation_id=conversation.id,
        project_id=project.id, description="Legacy cross-user task",
        status=AgentTaskStatus.EXECUTING,
    )

    async def _seed():
        async with session_factory() as db:
            db.add_all([attacker, owner, device, workspace, project, conversation, malicious_legacy_task])
            await db.commit()

    asyncio.run(_seed())

    conversation_id = str(conversation.id)
    event = connection_manager.get_cancel_event(conversation_id, user_id=str(owner.id))
    assert not event.is_set()

    try:
        client = TestClient(main_mod.app)
        attacker_headers = {
            "Authorization": f"Bearer {create_access_token(subject=str(attacker.id))}"
        }
        owner_headers = {
            "Authorization": f"Bearer {create_access_token(subject=str(owner.id))}"
        }

        foreign_create = client.post("/api/tasks/", headers=attacker_headers, json={
            "conversation_id": conversation_id,
            "project_id": str(project.id),
            "description": "Attempt to attach to another user's conversation",
        })
        assert foreign_create.status_code == 404

        valid_create = client.post("/api/tasks/", headers=owner_headers, json={
            "conversation_id": conversation_id,
            "project_id": str(project.id),
            "description": "Owner task",
        })
        assert valid_create.status_code == 201

        cross_user_cancel = client.post(
            f"/api/tasks/{malicious_legacy_task.id}/cancel",
            headers=attacker_headers,
        )
        assert cross_user_cancel.status_code == 200
        assert cross_user_cancel.json()["status"] == "CANCELLED"
        assert not event.is_set(), "A task owned by another user must not cancel the conversation run"
    finally:
        connection_manager.clear_cancel(conversation_id)
        main_mod.app.dependency_overrides.pop(get_db, None)
        asyncio.run(engine.dispose())
