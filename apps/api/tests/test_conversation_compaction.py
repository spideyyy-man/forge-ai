"""Durable semantic conversation compaction tests."""
import uuid

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.pool import StaticPool

from app.core.database import Base
import app.models  # noqa: F401 - register all metadata
from app.agents.conversation_compaction import (
    estimate_tokens,
    prepare_conversation_context,
    _message_payload,
    _normalise_summary,
    resolve_context_window,
    context_budget_for_model,
)
from app.models.conversation import Message, MessageRole
from app.models.conversation_context import ConversationContext


@pytest_asyncio.fixture
async def db_session():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(engine, expire_on_commit=False)
    async with factory() as session:
        yield session
    await engine.dispose()


async def _seed_messages(db, conversation_id, count=16):
    messages = []
    for index in range(count):
        role = MessageRole.USER if index % 2 == 0 else MessageRole.ASSISTANT
        message = Message(
            conversation_id=conversation_id,
            role=role,
            content=f"Turn {index}: preserve decision and exact reference /workspace/file-{index}.py",
        )
        db.add(message)
        messages.append(message)
    await db.commit()
    return messages


def test_token_estimate_is_bounded_and_tokenizer_independent():
    assert estimate_tokens("") == 0
    assert estimate_tokens("abcd") == 1
    assert estimate_tokens("a" * 100) == 25


def test_context_window_prefers_selected_model_and_conservative_fallback():
    candidates = [
        {"model_id": "large", "litellm_id": "provider/large", "context_window": 128_000},
        {"model_id": "small", "litellm_id": "provider/small", "context_window": 8_192},
    ]
    assert resolve_context_window(candidates, "provider/large") == 128_000
    assert resolve_context_window(candidates, "unknown") == 8_192
    assert resolve_context_window([{"model_id": "discovered"}], "discovered") == 32_000
    assert resolve_context_window([{"model_id": "discovered"}], "other") == 32_000
    assert resolve_context_window([], None) == 128_000


def test_context_budget_scales_with_model_and_reserves_prompt_and_output():
    small = context_budget_for_model(8_192, "task " * 400, "repo " * 400)
    large = context_budget_for_model(128_000, "task", "repo")
    assert small["recent_message_tail"] == 4
    assert small["history_budget_tokens"] < large["history_budget_tokens"]
    assert small["fixed_prompt_tokens"] > 0
    assert small["reserved_tokens"] >= 1_024
    assert large["history_budget_tokens"] <= 7_000


def test_historical_message_secrets_are_redacted_before_model_context():
    message = Message(
        conversation_id=uuid.uuid4(),
        role=MessageRole.USER,
        content="use api_key='sk-abcdefghijklmnopqrstuvwxyz123456' for this test",
    )
    payload = _message_payload(message)
    assert "sk-abcdefghijklmnopqrstuvwxyz123456" not in payload["content"]
    assert "REDACTED" in payload["content"]


def test_summary_size_is_bounded_even_for_oversized_model_output():
    summary = _normalise_summary({
        "active_goal": "Keep the active task",
        "constraints": ["constraint " + ("x" * 1900) for _ in range(30)],
        "decisions": ["decision " + ("y" * 1900) for _ in range(30)],
        "completed_work": ["completed " + ("z" * 1900) for _ in range(30)],
        "open_items": ["open " + ("a" * 1900) for _ in range(30)],
        "important_references": ["reference " + ("b" * 1900) for _ in range(30)],
    })
    assert summary is not None
    assert len(__import__("json").dumps(summary, ensure_ascii=False)) <= 12_000
    assert summary["active_goal"] == "Keep the active task"


@pytest.mark.asyncio
async def test_small_model_window_reduces_recent_tail_and_bounds_injected_context(db_session):
    conversation_id = uuid.uuid4()
    await _seed_messages(db_session, conversation_id, 16)

    result = await prepare_conversation_context(
        db_session, conversation_id, "current task", context_window=8_192,
        repo_context="repository context " * 100,
    )

    assert result["context_budget"]["recent_message_tail"] == 4
    assert len(result["context"]) <= result["context_budget"]["history_budget_chars"]
    assert "Turn 15" in result["context"]


@pytest.mark.asyncio
async def test_compaction_persists_summary_without_deleting_raw_messages(db_session):
    conversation_id = uuid.uuid4()
    messages = await _seed_messages(db_session, conversation_id, 16)
    calls = []

    async def summarize(prior, older):
        calls.append((prior, older))
        return {
            "active_goal": "Finish the Forge feature",
            "constraints": ["Local-first"],
            "decisions": ["Keep raw messages immutable"],
            "completed_work": ["Implemented conversation memory"],
            "open_items": ["Run full suite"],
            "important_references": ["/workspace/file-7.py"],
        }

    result = await prepare_conversation_context(
        db_session, conversation_id, "not in stored history", summarize=summarize
    )

    assert result["compacted"] is True
    assert result["covered_message_count"] == 8
    assert len(calls) == 1
    assert len(calls[0][1]) == 8
    assert "COMPACTED CONVERSATION MEMORY" in result["context"]
    assert "RECENT CONVERSATION" in result["context"]

    stored = (await db_session.execute(
        select(ConversationContext).where(ConversationContext.conversation_id == conversation_id)
    )).scalar_one()
    raw = (await db_session.execute(
        select(Message).where(Message.conversation_id == conversation_id)
    )).scalars().all()
    assert stored.summary["active_goal"] == "Finish the Forge feature"
    assert stored.covered_through_message_id == messages[7].id
    assert stored.covered_message_count == 8
    assert len(raw) == 16
    assert raw[0].content == messages[0].content


@pytest.mark.asyncio
async def test_existing_summary_is_not_recompacted_when_no_new_old_messages(db_session):
    conversation_id = uuid.uuid4()
    await _seed_messages(db_session, conversation_id, 16)

    async def summarize(prior, older):
        return {
            "active_goal": "Persisted goal",
            "constraints": [],
            "decisions": [],
            "completed_work": [],
            "open_items": [],
            "important_references": [],
        }

    await prepare_conversation_context(db_session, conversation_id, "no current prompt", summarize)
    called_again = False

    async def should_not_run(prior, older):
        nonlocal called_again
        called_again = True
        raise AssertionError("already-covered history must not be compacted again")

    result = await prepare_conversation_context(
        db_session, conversation_id, "no current prompt", should_not_run
    )
    assert result["compacted"] is False
    assert called_again is False
    assert "Persisted goal" in result["context"]


@pytest.mark.asyncio
async def test_invalid_summary_preserves_history_excerpt_and_does_not_advance_cursor(db_session):
    conversation_id = uuid.uuid4()
    await _seed_messages(db_session, conversation_id, 16)

    async def invalid_summary(prior, older):
        return "not json"

    result = await prepare_conversation_context(
        db_session, conversation_id, "no current prompt", invalid_summary
    )
    assert result["compacted"] is False
    assert "OLDER HISTORY EXCERPT" in result["context"]
    assert result["context"].count("Turn 0") == 1
    stored = (await db_session.execute(
        select(ConversationContext).where(ConversationContext.conversation_id == conversation_id)
    )).scalar_one_or_none()
    assert stored is None


@pytest.mark.asyncio
async def test_current_user_prompt_is_not_duplicated_in_recent_history(db_session):
    conversation_id = uuid.uuid4()
    await _seed_messages(db_session, conversation_id, 3)
    db_session.add(Message(
        conversation_id=conversation_id,
        role=MessageRole.USER,
        content="current request text",
    ))
    await db_session.commit()

    result = await prepare_conversation_context(
        db_session, conversation_id, "current request text"
    )
    assert "current request text" not in result["context"]
    assert "Turn 2" in result["context"]


@pytest.mark.asyncio
async def test_compaction_is_incremental_and_merges_previous_summary(db_session):
    conversation_id = uuid.uuid4()
    await _seed_messages(db_session, conversation_id, 16)
    summaries = []

    async def summarize(prior, older):
        summaries.append((prior, older))
        return {
            "active_goal": "Continue the same Forge task",
            "constraints": ["Preserve existing user changes"],
            "decisions": ["Use durable context snapshots"],
            "completed_work": [f"Compaction pass {len(summaries)}"],
            "open_items": ["Finish verification"],
            "important_references": [],
        }

    first = await prepare_conversation_context(db_session, conversation_id, "prompt", summarize)
    assert first["compacted"] is True
    for index in range(6):
        role = MessageRole.USER if index % 2 == 0 else MessageRole.ASSISTANT
        db_session.add(Message(
            conversation_id=conversation_id,
            role=role,
            content=f"Additional turn {index}",
        ))
    await db_session.commit()

    second = await prepare_conversation_context(db_session, conversation_id, "prompt", summarize)
    assert second["compacted"] is True
    assert len(summaries) == 2
    assert summaries[1][0]["active_goal"] == "Continue the same Forge task"
    assert len(summaries[1][1]) == 6
    stored = (await db_session.execute(
        select(ConversationContext).where(ConversationContext.conversation_id == conversation_id)
    )).scalar_one()
    assert stored.covered_message_count == 14
    assert stored.summary["completed_work"] == ["Compaction pass 2"]
