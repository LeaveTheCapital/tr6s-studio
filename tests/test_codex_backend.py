import os
import sys
import textwrap

import pytest

from tr6s import codex_backend


def fake_codex(tmp_path, monkeypatch, script):
    executable = tmp_path / "codex"
    preamble = """
        import json
        import os
        import sys
        import time

        def receive():
            return json.loads(sys.stdin.readline())

        def send(**message):
            print(json.dumps(message), flush=True)

        def respond(request, result):
            send(id=request["id"], result=result)
    """
    executable.write_text(
        f"#!{sys.executable}\n" + textwrap.dedent(preamble) + textwrap.dedent(script),
        encoding="utf-8",
    )
    executable.chmod(0o755)
    monkeypatch.setattr(codex_backend.shutil, "which", lambda _: str(executable))


def test_codex_turn_routes_only_current_tool_calls_and_returns_final_answer(tmp_path, monkeypatch):
    monkeypatch.setenv("TR6S_MIDI_PORT", "studio port")
    fake_codex(tmp_path, monkeypatch, """
        assert sys.argv[1:3] == ["app-server", "--stdio"]
        assert "mcp_servers={}" in sys.argv
        for feature in ("apps", "shell_tool", "plugins"):
            assert sys.argv[sys.argv.index(feature) - 1] == "--disable"
        assert os.listdir(".") == []
        assert "TR6S_MIDI_PORT" not in os.environ

        request = receive()
        assert request["method"] == "initialize"
        assert request["params"]["capabilities"]["experimentalApi"] is True
        respond(request, {})
        assert receive() == {"method": "initialized"}

        request = receive()
        assert request["method"] == "thread/start"
        options = request["params"]
        assert options["ephemeral"] is True
        assert options["approvalPolicy"] == "never"
        assert options["sandbox"] == "read-only"
        assert options["environments"] == []
        assert options["developerInstructions"] == "Use the port check."
        assert options["dynamicTools"] == [{
            "type": "function", "name": "port_check", "description": "Check the port",
            "inputSchema": {"type": "object"},
        }]
        respond(request, {"thread": {"id": "studio"}})

        request = receive()
        assert request["method"] == "turn/start"
        assert request["params"]["threadId"] == "studio"
        assert request["params"]["input"][0]["text"] == "Is the port ready?"
        call = {
            "threadId": "studio", "turnId": "current", "tool": "port_check",
            "callId": "check", "arguments": {"midi": "port"},
        }
        send(id=3, method="item/tool/call", params=call)
        respond(request, {"turn": {"id": "current"}})
        reply = receive()
        assert reply["id"] == 3
        assert reply["result"]["success"] is True
        output, = reply["result"]["contentItems"]
        assert output["type"] == "inputText"
        assert json.loads(output["text"]) == {"ok": True, "result": {"ready": True}}

        send(id="duplicate", method="item/tool/call", params=call)
        assert receive() == dict(reply, id="duplicate")
        for invalid in (
            dict(call, turnId="old"), dict(call, tool="shell"), dict(call, arguments=[]),
        ):
            send(id="invalid", method="item/tool/call", params=invalid)
            assert receive()["result"]["success"] is False
        send(id="denied", method="item/commandExecution/requestApproval", params={})
        assert receive()["error"]["code"] == -32601

        for phase, turn, text in (
            ("commentary", "current", "Checking..."),
            ("final_answer", "old", "Stale reply."),
            ("final_answer", "current", "The port is ready."),
        ):
            send(method="item/completed", params={
                "threadId": "studio", "turnId": turn,
                "item": {"id": text, "type": "agentMessage", "phase": phase, "text": text},
            })
        send(method="turn/completed", params={
            "threadId": "studio", "turn": {"id": "current", "status": "completed"},
        })
    """)
    calls = []

    def tool(name, args):
        calls.append((name, args))
        return {"ok": True, "result": {"ready": True}}

    reply = codex_backend.run_codex(
        "Is the port ready?",
        [{"name": "port_check", "description": "Check the port", "inputSchema": {"type": "object"}}],
        tool,
        instructions="Use the port check.",
    )

    assert reply == "The port is ready."
    assert calls == [("port_check", {"midi": "port"})]


def test_codex_turn_reaps_a_stalled_app_server(tmp_path, monkeypatch):
    pid_file = tmp_path / "pid"
    fake_codex(tmp_path, monkeypatch, f"""
        request = receive()
        with open({str(pid_file)!r}, "w") as pid_file:
            pid_file.write(str(os.getpid()))
        time.sleep(60)
    """)
    monkeypatch.setattr(codex_backend, "TURN_TIMEOUT", 0.5)

    with pytest.raises(codex_backend.CodexError, match="timed out"):
        codex_backend.run_codex("Hello", [], lambda *_: pytest.fail("Unexpected tool call"),
                                instructions="")

    with pytest.raises(ProcessLookupError):
        os.kill(int(pid_file.read_text()), 0)
