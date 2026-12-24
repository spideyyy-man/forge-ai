"""A chat that cannot be recorded must report it and free the conversation."""
import uuid

import pytest

from app.agents import chat_execution, run_store
from app.websocket.manager import connection_manager


@pytest.mark.asyncio
async def test_chat_frees_the_conversation_when_no_record_can_be_made(monkeypatch):
    sent = []

    async def no_record(*args, **kwargs):
        return None

    async def send(user_id, event):
        sent.append(event["event_type"])

    monkeypatch.setattr(run_store, "start_run", no_record)
    monkeypatch.setattr(connection_manager, "send_to_user", send)
    conversation, user = str(uuid.uuid4()), str(uuid.uuid4())
    connection_manager.register_active_run(conversation, user)
    await chat_execution.run_chat_completion(conversation, user, "hi", None, None)
    assert sent == ["error"]
    assert not connection_manager.is_run_active(conversation)
