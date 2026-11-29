import httpx
import pytest

from app.memory.jarvis_bridge import JarvisBridge


@pytest.mark.asyncio
async def test_get_context_formats_approved_memory_and_other_agent_activity():
    async def handler(request):
        assert request.url.path == "/api/agent/v1/context"
        assert request.headers["authorization"] == "Bearer test-agent-token"
        assert request.headers["host"] == "127.0.0.1:8765"
        body = __import__("json").loads(request.content)
        assert body["project"] == "Forge AI"
        return httpx.Response(200, json={
            "memories": [{
                "kind": "decision", "source_agent": "claude-code", "confidence": 0.94,
                "content": "Use the gateway for cross-agent context.",
            }],
            "agent_activity": {"tasks": [
                {"app": "Claude Code", "project": "Forge AI", "status": "active"},
                {"app": "Codex", "project": "Forge AI", "status": "completed"},
            ]},
        })

    bridge = JarvisBridge(
        base_url="http://127.0.0.1:8765",
        token="test-agent-token",
        transport=httpx.MockTransport(handler),
    )
    result = await bridge.get_context("Forge AI", "agent memory")
    assert "Use the gateway for cross-agent context." in result
    assert "Claude Code" in result and "active" in result
    assert "Codex" not in result


@pytest.mark.asyncio
async def test_propose_memory_stays_a_pending_proposal():
    async def handler(request):
        assert request.url.path == "/api/agent/v1/memory/proposals"
        body = __import__("json").loads(request.content)
        assert body["scope"] == "project"
        assert body["project"] == "Forge AI"
        assert body["task_id"] == ""
        assert body["content"] == "Forge uses a bounded plan inspect edit verify loop."
        return httpx.Response(200, json={"id": "sm_pending", "status": "proposed"})

    bridge = JarvisBridge(
        base_url="http://127.0.0.1:8765",
        token="test-agent-token",
        transport=httpx.MockTransport(handler),
    )
    result = await bridge.propose_memory(
        "Forge uses a bounded plan inspect edit verify loop.",
        "Forge AI", kind="decision", evidence={"source": "verified implementation"},
    )
    assert result["status"] == "proposed"


@pytest.mark.asyncio
async def test_context_fails_open_when_jarvis_is_unavailable():
    async def handler(request):
        return httpx.Response(503, json={"detail": "offline"})

    bridge = JarvisBridge(
        base_url="http://127.0.0.1:8765",
        token="test-agent-token",
        transport=httpx.MockTransport(handler),
    )
    assert await bridge.get_context("Forge AI", "architecture") == ""


@pytest.mark.asyncio
async def test_bridge_refuses_nonlocal_endpoints():
    bridge = JarvisBridge(base_url="https://example.com", token="test-agent-token")
    assert await bridge.get_context("Forge AI", "architecture") == ""
    with pytest.raises(RuntimeError):
        await bridge.propose_memory("fact", "Forge AI")
