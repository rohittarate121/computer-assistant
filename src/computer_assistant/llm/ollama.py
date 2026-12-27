"""Talks to Ollama running on this computer, using only the standard library.

The address is fixed to this machine, proxies and redirects are not followed, and
cloud models are refused, so nothing leaves the computer through this adapter.
"""

import json
import urllib.error
import urllib.request
from collections.abc import Callable
from typing import Any

from computer_assistant.llm.base import LLMError, Message, Reply, ToolCall, ToolOffer

BASE_URL = "http://127.0.0.1:11434"
DEFAULT_MODEL = "qwen3.5:2b-q4_K_M"
_TIMEOUT_S = 180.0  # a small computer can be slow, especially the first time
_MAX_REPLY_BYTES = 1_000_000
_CONTEXT_TOKENS = 4096  # a larger context needs more RAM

Send = Callable[[str, dict[str, Any]], dict[str, Any]]


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *args: Any, **kwargs: Any) -> None:
        return None


def _post(path: str, payload: dict[str, Any]) -> dict[str, Any]:
    opener = urllib.request.build_opener(urllib.request.ProxyHandler({}), _NoRedirect())
    request = urllib.request.Request(
        BASE_URL + path,
        data=json.dumps(payload).encode(),
        headers={"Content-Type": "application/json"},
    )
    try:
        with opener.open(request, timeout=_TIMEOUT_S) as response:
            body = response.read(_MAX_REPLY_BYTES + 1)
        if len(body) > _MAX_REPLY_BYTES:
            raise LLMError("the reply from Ollama was too large")
        parsed = json.loads(body)
    except urllib.error.HTTPError as exc:
        if exc.code == 404:
            raise LLMError("the model is not downloaded (run: ollama pull)") from exc
        raise LLMError(f"Ollama returned error {exc.code}") from exc
    except TimeoutError as exc:
        raise LLMError("Ollama took too long to answer") from exc
    except OSError as exc:
        raise LLMError("Ollama could not be reached (is it running?)") from exc
    except ValueError as exc:
        raise LLMError("the reply from Ollama was not valid") from exc
    if not isinstance(parsed, dict):
        raise LLMError("the reply from Ollama was not valid")
    return parsed


def _to_wire(message: Message) -> dict[str, Any]:
    wire: dict[str, Any] = {"role": message.role.value, "content": message.text}
    if message.tool_calls:
        wire["tool_calls"] = [
            {"type": "function", "function": {"name": call.name, "arguments": {}}}
            for call in message.tool_calls
        ]
    if message.tool_name is not None:
        wire["tool_name"] = message.tool_name
    return wire


def _offer_to_wire(offer: ToolOffer) -> dict[str, Any]:
    return {
        "type": "function",
        "function": {
            "name": offer.name,
            "description": offer.description,
            "parameters": {"type": "object", "properties": {}},
        },
    }


def parse_reply(raw: dict[str, Any]) -> Reply:
    """Keep the text and the tool names. Any arguments the model made up are dropped."""
    try:
        message = raw["message"]
        calls = tuple(
            ToolCall(name=call["function"]["name"])
            for call in message.get("tool_calls") or []
        )
        return Reply(text=message.get("content") or "", tool_calls=calls)
    except (KeyError, TypeError, AttributeError, ValueError) as exc:
        raise LLMError("the reply from Ollama could not be understood") from exc


class OllamaLLM:
    name = "ollama"
    is_local = True

    def __init__(self, model: str = DEFAULT_MODEL, send: Send = _post) -> None:
        if model.lower().endswith("cloud"):
            raise LLMError("cloud models are not allowed, choose a downloaded model")
        self.model = model
        self._send = send
        self._checked = False

    def _check_model_is_local(self) -> None:
        """A cloud model can be renamed, so ask Ollama before sending any facts."""
        if self._checked:
            return
        info = self._send("/api/show", {"model": self.model})
        if info.get("remote_host") or info.get("remote_model"):
            raise LLMError("this model runs in the cloud, choose a downloaded model")
        self._checked = True

    def chat(
        self, messages: tuple[Message, ...], tools: tuple[ToolOffer, ...]
    ) -> Reply:
        self._check_model_is_local()
        payload: dict[str, Any] = {
            "model": self.model,
            "messages": [_to_wire(message) for message in messages],
            "stream": False,
            "think": False,
            "options": {"temperature": 0, "num_ctx": _CONTEXT_TOKENS},
        }
        if tools:
            payload["tools"] = [_offer_to_wire(offer) for offer in tools]
        return parse_reply(self._send("/api/chat", payload))
