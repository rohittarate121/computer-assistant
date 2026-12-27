import json
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

import pytest

from computer_assistant.llm import ollama
from computer_assistant.llm.base import LLMError, Message, Role, ToolCall, ToolOffer
from computer_assistant.llm.ollama import OllamaLLM, parse_reply

QUESTION = (Message(role=Role.USER, text="hi"),)
OFFERS = (ToolOffer(name="get_memory_info", description="memory"),)


class Recorder:
    def __init__(self, show=None):
        self.sent = []
        self.show = show or {}

    def __call__(self, path, payload):
        self.sent.append((path, payload))
        return self.show if path == "/api/show" else {"message": {"content": "hello"}}


def test_the_request_is_built_correctly():
    send = Recorder()
    messages = (
        *QUESTION,
        Message(role=Role.ASSISTANT, tool_calls=(ToolCall(name="get_memory_info"),)),
        Message(role=Role.TOOL, tool_name="get_memory_info", text="{}"),
    )
    assert OllamaLLM("m", send).chat(messages, OFFERS).text == "hello"
    path, payload = send.sent[-1]
    assert path == "/api/chat"
    assert payload["stream"] is False
    assert payload["tools"][0]["function"]["name"] == "get_memory_info"
    assert payload["messages"][1]["tool_calls"][0]["function"]["arguments"] == {}
    assert payload["messages"][2]["tool_name"] == "get_memory_info"


def test_arguments_made_up_by_the_model_are_dropped():
    call = {"function": {"name": "get_memory_info", "arguments": {"command": "dir"}}}
    reply = parse_reply({"message": {"content": "", "tool_calls": [call]}})
    assert reply.tool_calls == (ToolCall(name="get_memory_info"),)


@pytest.mark.parametrize(
    "raw",
    [
        {},
        {"message": None},
        {"message": {"content": ""}},
        {"message": {"tool_calls": [{}]}},
    ],
)
def test_a_bad_reply_is_an_error(raw):
    with pytest.raises(LLMError):
        parse_reply(raw)


@pytest.mark.parametrize("model", ["gpt-oss:120b-cloud", "some-model:CLOUD"])
def test_cloud_model_names_are_refused(model):
    with pytest.raises(LLMError):
        OllamaLLM(model)


def test_a_renamed_cloud_model_is_refused_before_anything_is_sent():
    send = Recorder(show={"remote_host": "https://example.com"})
    with pytest.raises(LLMError):
        OllamaLLM("innocent", send).chat(QUESTION, ())
    assert [path for path, _ in send.sent] == ["/api/show"]


def test_the_address_is_this_computer():
    assert ollama.BASE_URL.startswith("http://127.0.0.1:")


@pytest.fixture
def server(monkeypatch):
    """A tiny stand-in for Ollama, so the real network code runs."""
    answer = {"status": 200, "body": json.dumps({"ok": True})}

    class Handler(BaseHTTPRequestHandler):
        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            self.send_response(answer["status"])
            self.send_header("Location", "http://127.0.0.1:9/elsewhere")
            self.end_headers()
            self.wfile.write(answer["body"].encode())

        def log_message(self, *args):
            pass

    httpd = HTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=httpd.serve_forever, daemon=True).start()
    monkeypatch.setattr(ollama, "BASE_URL", f"http://127.0.0.1:{httpd.server_port}")
    monkeypatch.setenv("HTTP_PROXY", "http://127.0.0.1:9")  # must be ignored
    yield answer
    httpd.shutdown()
    httpd.server_close()


def test_a_real_request_works_and_ignores_proxies(server):
    assert ollama._post("/api/chat", {}) == {"ok": True}


@pytest.mark.parametrize(
    ("status", "body", "message"),
    [
        (404, "", "not downloaded"),
        (500, "", "error 500"),
        (302, "", "error 302"),
        (200, "not json", "not valid"),
        (200, "[]", "not valid"),
    ],
)
def test_server_problems_become_clear_errors(server, status, body, message):
    server.update(status=status, body=body)
    with pytest.raises(LLMError, match=message):
        ollama._post("/api/chat", {})
