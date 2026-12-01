"""Run a signed-in Codex turn with Studio's Python tools."""

from __future__ import annotations

import contextlib
import json
import os
import selectors
import shutil
import signal
import subprocess
import tempfile
import time
from collections import deque
from collections.abc import Callable

from . import __version__


TURN_TIMEOUT = 180
_DISABLED_FEATURES = (
    "apps", "plugins", "remote_plugin", "hooks", "shell_tool", "unified_exec",
    "multi_agent_v2", "code_mode", "skill_search", "view_image",
)
_ENV_KEYS = (
    "PATH", "HOME", "CODEX_HOME", "USER", "LOGNAME", "LANG", "LC_ALL",
    "XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_RUNTIME_DIR",
    "DBUS_SESSION_BUS_ADDRESS", "SSL_CERT_FILE", "SSL_CERT_DIR",
)
_TOOL_CALL = "item/tool/call"
_ITEM_COMPLETED = "item/completed"
_TURN_COMPLETED = "turn/completed"


class CodexError(RuntimeError):
    """The Codex app-server could not complete the Studio turn."""


class _Connection:
    def __init__(
        self, process: subprocess.Popen, selector: selectors.BaseSelector, deadline: float,
    ):
        assert process.stdin is not None and process.stdout is not None
        self._reader = process.stdout.fileno()
        self._writer = process.stdin.fileno()
        os.set_blocking(self._reader, False)
        os.set_blocking(self._writer, False)
        self._selector = selector
        self._deadline = deadline
        self._buffer = bytearray()
        self._next_id = 0

    def _wait(self, fd: int, event: int) -> None:
        self._selector.register(fd, event)
        try:
            remaining = self._deadline - time.monotonic()
            if remaining > 0 and self._selector.select(remaining):
                return
        finally:
            self._selector.unregister(fd)
        raise CodexError("The Codex turn timed out.")

    def send(self, message: dict) -> None:
        data = memoryview((json.dumps(message) + "\n").encode())
        while data:
            self._wait(self._writer, selectors.EVENT_WRITE)
            data = data[os.write(self._writer, data):]

    def receive(self) -> dict:
        while (end := self._buffer.find(b"\n")) == -1:
            self._wait(self._reader, selectors.EVENT_READ)
            chunk = os.read(self._reader, 65536)
            if not chunk:
                raise CodexError("Codex app-server closed before the turn completed.")
            self._buffer.extend(chunk)
        message = json.loads(self._buffer[:end])
        del self._buffer[:end + 1]
        if not isinstance(message, dict):
            raise CodexError("Codex app-server sent an invalid message.")
        return message

    def reject(self, request: dict) -> None:
        self.send({
            "id": request["id"],
            "error": {"code": -32601, "message": "Studio does not support this request."},
        })

    def request(self, method: str, params: dict, pending: deque[dict] | None = None) -> dict:
        self._next_id += 1
        request_id = self._next_id
        self.send({"id": request_id, "method": method, "params": params})
        while True:
            message = self.receive()
            event = message.get("method")
            if event is None and message.get("id") == request_id:
                if "error" in message:
                    raise CodexError(f"Codex {method} failed: {message['error']['message']}")
                return message["result"]
            if pending is not None and event in (_TOOL_CALL, _ITEM_COMPLETED, _TURN_COMPLETED):
                pending.append(message)
            elif event is not None and "id" in message:
                self.reject(message)


def _tool_reply(
    params: object,
    thread_id: str,
    turn_id: str,
    allowed_tools: set[str],
    call_tool: Callable[[str, dict], dict],
    replies: dict[str, dict],
) -> dict:
    if not isinstance(params, dict):
        return _tool_result({"ok": False, "error": "Invalid Studio tool request."})
    name = params.get("tool")
    arguments = params.get("arguments")
    call_id = params.get("callId")
    if (
        params.get("threadId") != thread_id
        or params.get("turnId") != turn_id
        or params.get("namespace") is not None
        or not isinstance(name, str)
        or name not in allowed_tools
        or not isinstance(arguments, dict)
        or not isinstance(call_id, str)
    ):
        return _tool_result({"ok": False, "error": "Invalid Studio tool request."})
    if call_id not in replies:
        try:
            replies[call_id] = _tool_result(call_tool(name, arguments))
        except Exception:
            replies[call_id] = _tool_result({"ok": False, "error": "Studio tool execution failed."})
    return replies[call_id]


def _tool_result(result: dict) -> dict:
    return {
        "success": result["ok"] is True,
        "contentItems": [{"type": "inputText", "text": json.dumps(result, allow_nan=False)}],
    }


def _run_turn(
    connection: _Connection,
    prompt: str,
    tools: list[dict],
    call_tool: Callable[[str, dict], dict],
    instructions: str,
) -> str:
    connection.request("initialize", {
        "clientInfo": {"name": "tr6s_studio", "title": "TR-6S Studio", "version": __version__},
        "capabilities": {"experimentalApi": True},
    })
    connection.send({"method": "initialized"})
    started = connection.request("thread/start", {
        "ephemeral": True,
        "approvalPolicy": "never",
        "sandbox": "read-only",
        "environments": [],
        "developerInstructions": instructions,
        "dynamicTools": [{**tool, "type": "function"} for tool in tools],
    })
    thread_id = started["thread"]["id"]
    allowed_tools = {tool["name"] for tool in tools}
    pending: deque[dict] = deque()
    started = connection.request("turn/start", {
        "threadId": thread_id,
        "input": [{"type": "text", "text": prompt, "text_elements": []}],
    }, pending)
    turn_id = started["turn"]["id"]
    replies: dict[str, dict] = {}
    final_answer = ""
    last_answer = ""
    while True:
        message = pending.popleft() if pending else connection.receive()
        method = message.get("method")
        if method == _TOOL_CALL:
            result = _tool_reply(message.get("params"), thread_id, turn_id, allowed_tools,
                                 call_tool, replies)
            connection.send({"id": message["id"], "result": result})
        elif method is not None and "id" in message:
            connection.reject(message)
        elif method == _ITEM_COMPLETED:
            params = message["params"]
            if params["threadId"] == thread_id and params["turnId"] == turn_id:
                item = params["item"]
                if item["type"] == "agentMessage":
                    phase = item.get("phase")
                    if phase == "final_answer":
                        final_answer = item["text"]
                    elif phase in (None, "partial_answer"):
                        last_answer = item["text"]
        elif method == _TURN_COMPLETED:
            params = message["params"]
            turn = params["turn"]
            if params["threadId"] != thread_id or turn["id"] != turn_id:
                continue
            if turn["status"] != "completed":
                detail = (turn.get("error") or {}).get("message") or turn["status"]
                raise CodexError(f"Codex could not complete the turn: {detail}")
            answer = final_answer or last_answer
            if not answer.strip():
                raise CodexError("Codex completed the turn without a reply.")
            return answer


def run_codex(
    prompt: str,
    tools: list[dict],
    call_tool: Callable[[str, dict], dict],
    *,
    instructions: str,
) -> str:
    """Expose the given tools for one turn through the local Codex sign-in."""
    executable = shutil.which("codex")
    if executable is None:
        raise CodexError("Install the Codex CLI and sign in with `codex login`.")
    command = [executable, "app-server", "--stdio"]
    for feature in _DISABLED_FEATURES:
        command.extend(("--disable", feature))
    for setting in (
        'web_search="disabled"', 'model_provider="openai"', "mcp_servers={}",
        "project_doc_max_bytes=0", "agents.enabled=false", "notify=[]",
    ):
        command.extend(("-c", setting))
    command.extend(("--enable", "omit_skill_descriptions", "--enable", "skip_host_skill_discovery"))
    environment = {key: os.environ[key] for key in _ENV_KEYS if key in os.environ}
    deadline = time.monotonic() + TURN_TIMEOUT
    try:
        with tempfile.TemporaryDirectory(prefix="tr6s-codex-") as cwd:
            with subprocess.Popen(
                command, cwd=cwd, env=environment, start_new_session=True,
                stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            ) as process, selectors.DefaultSelector() as selector:
                try:
                    connection = _Connection(process, selector, deadline)
                    return _run_turn(connection, prompt, tools, call_tool, instructions)
                finally:
                    with contextlib.suppress(ProcessLookupError):
                        os.killpg(process.pid, signal.SIGTERM)
                    try:
                        process.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        with contextlib.suppress(ProcessLookupError):
                            os.killpg(process.pid, signal.SIGKILL)
                        process.wait()
    except OSError as exc:
        raise CodexError(f"Could not communicate with Codex app-server: {exc}") from exc
    except (KeyError, TypeError, ValueError) as exc:
        raise CodexError("Codex app-server sent an invalid protocol message.") from exc
