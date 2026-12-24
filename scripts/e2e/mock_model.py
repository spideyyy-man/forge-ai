"""Scripted OpenAI-compatible model for end-to-end tests. Deterministic, free, offline.

"gpt-5-flaky" always answers 429 so automatic switching is exercised; "qwen-coder-steady"
plays a tiny coding session. Messages containing [audit:reject] make the auditor object once.
"""
import json
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

HELLO = "for number in range(1, 11):\n    print(number)\n"
PAGE = """<!doctype html><html><head><title>Counter</title></head><body><h1>Counter</h1>
<button onclick="this.textContent = 'Clicked ' + (++clicks)">Click me</button>
<script>let clicks = 0; localStorage.setItem("seen", "yes")</script></body></html>"""
MODELS = ["gpt-5-flaky", "qwen-coder-steady"]


def call(name, args, n):
    return {"role": "assistant", "content": None, "tool_calls": [
        {"index": 0, "id": f"call_{n}", "type": "function", "function": {"name": name, "arguments": json.dumps(args)}}]}


def reply(body):
    messages = body.get("messages", [])
    system = str(messages[0].get("content", "")) if messages else ""
    text = lambda value: {"role": "assistant", "content": value}
    if "planning stage" in system:
        return text(json.dumps({"steps": ["Look at the folder", "Create hello.py", "Run it and report"]}))
    if "audit stage" in system:
        evidence = str(messages[-1].get("content", ""))
        if "[audit:reject]" in evidence and "# reviewed" not in evidence:
            return text(json.dumps({"verdict": "changes_needed", "summary": "Missing a comment.",
                                    "findings": [{"file": "hello.py", "issue": "Add the '# reviewed' comment."}]}))
        return text(json.dumps({"verdict": "pass", "summary": "The change matches the task.", "findings": []}))
    if not body.get("tools"):
        return text("Nothing to summarise.")
    done = sum(1 for m in messages if m.get("role") == "tool")
    if any("Build a web page" in str(m.get("content", "")) for m in messages if m.get("role") == "user"):
        return text("Built index.html.") if done else call("apply_edit", {"path": "index.html", "content": PAGE}, "page")
    if any("independent reviewer" in str(m.get("content", "")) for m in messages):
        if done == 0:
            return call("apply_edit", {"path": "hello.py", "content": "# reviewed\n" + HELLO}, "fix")
        return text("Added the comment the reviewer asked for.")
    steps = [
        ("list_directory", {"path": "."}),
        ("apply_edit", {"path": "hello.py", "content": HELLO}),
        ("execute_command", {"command": "python hello.py"}),
    ]
    if done == 2 and "call it greet.py" in str(messages[-1].get("content", "")):
        return call("apply_edit", {"path": "greet.py", "content": HELLO}, "renamed")
    if any("call it greet.py" in str(m.get("content", "")) for m in messages):
        return text("Used the name you asked for.")
    if done < len(steps):
        return call(*steps[done], done)
    return text("Created hello.py and ran it; it printed 1 to 10.")


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def send(self, status, payload, content_type="application/json"):
        data = payload if isinstance(payload, bytes) else json.dumps(payload).encode()
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.send(200, {"data": [{"id": m, "object": "model"} for m in MODELS]})

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        model = body.get("model", "")
        if "flaky" in model:
            return self.send(429, {"error": {"message": "rate limit reached", "type": "rate_limit_error"}})
        message = reply(body)
        finish = "tool_calls" if message.get("tool_calls") else "stop"
        usage = {"prompt_tokens": 100, "completion_tokens": 20, "total_tokens": 120}
        base = {"id": "mock", "created": int(time.time()), "model": model}
        if not body.get("stream"):
            return self.send(200, {**base, "object": "chat.completion", "usage": usage,
                                   "choices": [{"index": 0, "message": message, "finish_reason": finish}]})
        chunks = [{**base, "object": "chat.completion.chunk",
                   "choices": [{"index": 0, "delta": message, "finish_reason": None}]},
                  {**base, "object": "chat.completion.chunk",
                   "choices": [{"index": 0, "delta": {}, "finish_reason": finish}]}]
        data = "".join(f"data: {json.dumps(c)}\n\n" for c in chunks) + "data: [DONE]\n\n"
        self.send(200, data.encode(), "text/event-stream")


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", int(sys.argv[1])), Handler).serve_forever()
