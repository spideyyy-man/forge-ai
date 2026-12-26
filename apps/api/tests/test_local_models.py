"""What running a real Ollama model through Forge turned up."""
import json
from types import SimpleNamespace

import app.providers.router as router_mod
from app.agents.engineering_loop import _printed_tool_call
from app.agents.workflow import should_repair, verification_node
from app.providers.router import ModelRouter, assemble_candidates

TOOLS = [{"type": "function", "function": {"name": "read_file"}}]


async def test_nothing_configured_never_reaches_a_provider(monkeypatch):
    called = []

    async def record(**kwargs):
        called.append(kwargs["model"])

    monkeypatch.setattr(router_mod.litellm, "acompletion", record)
    for run in (ModelRouter().execute_completion, ModelRouter().stream_completion):
        result = await run(messages=[{"role": "user", "content": "private code"}], configured_keys={})
        assert not result["success"] and "Add one in Models" in result["error"]
    assert called == []


async def test_only_ollama_set_up_stays_on_ollama(monkeypatch):
    called = []

    async def record(**kwargs):
        called.append(kwargs["model"])
        raise ConnectionError("connection refused")

    async def no_wait(_):
        pass

    monkeypatch.setattr(router_mod.litellm, "acompletion", record)
    monkeypatch.setattr(router_mod.asyncio, "sleep", no_wait)
    await ModelRouter().execute_completion(
        messages=[{"role": "user", "content": "hi"}], configured_keys={"OLLAMA": []}, allowed_providers=["OLLAMA"])
    assert called and all(model.startswith("ollama/") for model in called)


async def test_ollama_uses_the_chat_route_with_room_for_a_task(monkeypatch):
    sent = {}

    async def acompletion(**kwargs):
        sent.update(kwargs)

    facade = router_mod._LiteLLMFacade()
    monkeypatch.setattr(facade, "load", lambda: SimpleNamespace(acompletion=acompletion))
    await facade.acompletion(model="ollama/qwen3:4b", messages=[])
    assert sent["model"] == "ollama_chat/qwen3:4b" and sent["num_ctx"] == 16_384 and sent["timeout"] == 1800
    assert sent["max_tokens"] == 8192
    sent.clear()
    await facade.acompletion(model="groq/x", messages=[])
    assert sent == {"model": "groq/x", "messages": []}


def test_a_known_local_model_keeps_the_users_address():
    found = [{"model_id": "qwen2.5-coder:7b", "litellm_id": "ollama/qwen2.5-coder:7b", "provider": "OLLAMA",
              "api_base": "http://host.docker.internal:11434"}]
    [model] = assemble_candidates({"OLLAMA"}, {"OLLAMA": {"qwen2.5-coder:7b"}}, {"OLLAMA"}, found)
    assert model["api_base"] == "http://host.docker.internal:11434"


async def test_two_calls_with_the_same_number_stay_apart():
    def chunk(call_id, name):
        call = SimpleNamespace(index=0, id=call_id, function=SimpleNamespace(name=name, arguments="{}"))
        return SimpleNamespace(choices=[SimpleNamespace(delta=SimpleNamespace(content=None, tool_calls=[call]))])

    async def stream():
        yield chunk("a", "read_file")
        yield chunk("b", "apply_edit")

    result = await ModelRouter()._collect_streamed_completion(stream())
    assert [c.function.name for c in result.choices[0].message.tool_calls] == ["read_file", "apply_edit"]


def test_a_printed_tool_call_is_made_one_at_a_time():
    call = '{"name": "read_file", "arguments": {"path": "a.py"}}'
    for text in (call, f"```json\n{call}\n```", f"<tool_call>\n{call}\n</tool_call>",
                 f"Step 1, look:\n```json\n{call}\n```\nStep 2:\n```json\n{call.replace('a.py', 'b.py')}\n```"):
        [made] = _printed_tool_call(text, TOOLS)
        assert made["function"]["name"] == "read_file"
        assert json.loads(made["function"]["arguments"]) == {"path": "a.py"}
    for text in (f"The file says {call}", '{"name": "rm", "arguments": {}}', '{"name": "read_file"}', "[1]", "done", ""):
        assert _printed_tool_call(text, TOOLS) is None
    assert _printed_tool_call(call, None) is None


async def test_a_run_no_model_could_finish_is_failed_not_completed():
    state = {"status": "FAILED", "error": "every model failed", "device_id": "d", "modified_files": []}
    out = await verification_node(state)
    assert out["status"] == "FAILED" and out["error"] == "every model failed"
    assert should_repair({**state, **out}) == "completed"
