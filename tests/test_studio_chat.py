import json
from functools import partial
from http.client import HTTPConnection
from http.server import ThreadingHTTPServer
from threading import Thread

import pytest

from tr6s import studio_chat
from tr6s.offline import OfflineTransport
from tr6s.pattern import Pattern
from tr6s.sequencer import KIT_PARAMETERS
from tr6s.server import MAX_CHAT_BODY, VerifiedStudioHandler
from tr6s.tools import call
from tr6s.transport import TransportError


@pytest.fixture
def studio():
    transport = OfflineTransport()
    handler = partial(VerifiedStudioHandler, transport=transport)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01})
        thread.start()

        def send(body, *, headers=None):
            authority = f"127.0.0.1:{server.server_port}"
            request_headers = {"Content-Type": "application/json", "Origin": f"http://{authority}"}
            request_headers.update(headers or {})
            connection = HTTPConnection(authority, timeout=3)
            try:
                payload = body if isinstance(body, bytes) else json.dumps(body).encode()
                connection.request("POST", "/api/chat", payload, request_headers)
                response = connection.getresponse()
                return response.status, json.loads(response.read())
            finally:
                connection.close()

        try:
            yield transport, send
        finally:
            server.shutdown()
            thread.join()


def _request(transport):
    kit = call("kit.read_parameters", {"slot": 0}, transport=transport)
    return {
        "message": "Turn BD Tune up one on this kit.",
        "context": {"pattern_slot": 0, "variation": "H", "kit_slot": 0,
                    "track": "BD", "tracks": kit["tracks"]},
        "history": [{"role": "user", "text": "Which track is selected?"},
                    {"role": "assistant", "text": "BD."}],
    }


def _edit(tool, *, slot=0, expect=-4, value=-3):
    return tool("kit_edit_parameter", {"slot": slot, "instrument": "BD", "parameter": "tune",
                                       "expect": expect, "value": value})


def _kit_tune_offset():
    return KIT_PARAMETERS["tune"].blob_offset("BD")


def test_chat_returns_verified_edits_even_when_codex_exits_mid_turn(studio, monkeypatch):
    transport, send = studio
    request = _request(transport)
    baseline = transport.read_blob("kit", 0)

    def codex(prompt, tools, tool, *, instructions):
        assert json.loads(prompt) == request
        assert {spec["name"] for spec in tools} == {
            "kit_read_parameters", "kit_edit_parameter", "pattern_read_preview",
        }
        assert "expect" in next(spec["inputSchema"]["required"] for spec in tools
                                if spec["name"] == "kit_edit_parameter")
        assert tool("pattern_read_preview", {"slot": "1-01"})["result"]["kit"] == 1
        first = _edit(tool)["result"]
        assert first["after"] == -3
        second = _edit(tool, expect=first["after"], value=-2)["result"]
        assert second["after"] == -2
        raise studio_chat.CodexError("Codex connection closed.")

    monkeypatch.setattr(studio_chat, "run_codex", codex)
    status, body = send(request)
    assert status == 200
    assert body == {
        "reply": "Codex could not complete this turn.",
        "edits": [{"slot": 0, "track": "BD", "parameter": "tune", "before": -4,
                   "after": -3, "changed": True},
                  {"slot": 0, "track": "BD", "parameter": "tune", "before": -3,
                   "after": -2, "changed": True}],
        "errors": ["Codex connection closed."],
        "needs_refresh": False,
    }
    expected = bytearray(baseline)
    expected[_kit_tune_offset()] += 2
    assert transport.read_blob("kit", 0) == expected


@pytest.mark.parametrize("read_first", [False, True])
def test_chat_cannot_replace_a_stale_displayed_value(studio, monkeypatch, read_first):
    transport, send = studio
    request = _request(transport)
    call("kit.edit_parameter", {"slot": 0, "instrument": "BD", "parameter": "tune",
                                "expect": -4, "value": -3}, transport=transport)
    baseline = transport.read_blob("kit", 0)

    def codex(prompt, tools, tool, *, instructions):
        if read_first:
            error = tool("kit_read_parameters", {"slot": 0})
            assert not error["ok"] and "Studio shows -4" in error["error"]
        error = _edit(tool, value=-2)
        assert not error["ok"]
        if not read_first:
            assert "is -3, expected -4" in error["error"]
        assert not _edit(tool, expect=-3, value=-2)["ok"]
        return "Refresh the pattern before editing."

    monkeypatch.setattr(studio_chat, "run_codex", codex)
    status, body = send(request)
    assert status == 200
    assert body["reply"] == "Refresh the pattern before editing."
    assert body["edits"] == []
    assert body["errors"]
    assert body["needs_refresh"] is True
    assert transport.read_blob("kit", 0) == baseline


def test_chat_refuses_when_playback_is_running(studio, monkeypatch):
    transport, send = studio
    request = _request(transport)
    read = transport.read_blob
    baseline = read("kit", 0)

    def playing(kind, slot):
        raise TransportError("stop TR-6S playback before a bulk read")

    def codex(prompt, tools, tool, *, instructions):
        assert not _edit(tool)["ok"]
        return "Stop playback before editing the kit."

    monkeypatch.setattr(transport, "read_blob", playing)
    monkeypatch.setattr(studio_chat, "run_codex", codex)
    status, body = send(request)
    assert status == 200
    assert body == {"reply": "Stop playback before editing the kit.", "edits": [],
                    "errors": ["stop TR-6S playback before a bulk read"], "needs_refresh": False}
    assert read("kit", 0) == baseline


def test_chat_checks_the_pattern_still_points_to_the_shown_kit(studio, monkeypatch):
    transport, send = studio
    request = _request(transport)
    baseline = transport.read_blob("kit", 0)
    pattern = Pattern.from_bytes(transport.read_blob("pattern", 0))
    pattern.kit = 1
    transport._blobs["pattern", 0] = pattern.to_bytes()

    def codex(prompt, tools, tool, *, instructions):
        assert not _edit(tool)["ok"]
        return "The pattern's kit assignment changed."

    monkeypatch.setattr(studio_chat, "run_codex", codex)
    status, body = send(request)
    assert status == 200
    assert body["edits"] == []
    assert "now points to kit 002" in body["errors"][0]
    assert body["needs_refresh"] is True
    assert transport.read_blob("kit", 0) == baseline


def test_chat_requests_refresh_when_a_write_cannot_be_verified(studio, monkeypatch):
    transport, send = studio
    request = _request(transport)
    read = transport.read_blob
    write = transport._write_kit_parameter
    write_sent = False

    def edit(*args):
        nonlocal write_sent
        write(*args)
        write_sent = True

    def interrupted(kind, slot):
        if write_sent:
            raise TransportError("stop TR-6S playback before a bulk read")
        return read(kind, slot)

    def codex(prompt, tools, tool, *, instructions):
        assert not _edit(tool)["ok"]
        return "Refresh the pattern to check the kit."

    monkeypatch.setattr(transport, "_write_kit_parameter", edit)
    monkeypatch.setattr(transport, "read_blob", interrupted)
    monkeypatch.setattr(studio_chat, "run_codex", codex)
    status, body = send(request)
    assert status == 200
    assert body["edits"] == []
    assert "could not confirm" in body["errors"][0]
    assert body["needs_refresh"] is True
    assert read("kit", 0)[_kit_tune_offset()] == 125


def test_chat_only_dispatches_verified_tools_to_the_shown_slots(studio, monkeypatch):
    transport, send = studio
    request = _request(transport)
    baseline = transport.read_blob("kit", 0)

    def codex(prompt, tools, tool, *, instructions):
        assert not tool("device_transport", {"action": "start"})["ok"]
        assert not tool("pattern_read_preview", {"slot": "1-02"})["ok"]
        assert not tool("pattern_read_preview", {"slot": "9-00"})["ok"]
        assert not tool("kit_read_parameters", {"slot": 1})["ok"]
        assert not _edit(tool, slot=1)["ok"]
        assert not _edit(tool, expect=-3)["ok"]
        return "Those tools were refused."

    monkeypatch.setattr(studio_chat, "run_codex", codex)
    status, body = send(request)
    assert status == 200
    assert body["edits"] == []
    assert len(body["errors"]) == 5
    assert body["needs_refresh"] is False
    assert transport.read_blob("kit", 0) == baseline


def test_chat_rejects_untrusted_origins_and_malformed_or_unbounded_requests(studio, monkeypatch):
    transport, send = studio
    request = _request(transport)
    monkeypatch.setattr(studio_chat, "run_codex", lambda *args, **kwargs: pytest.fail("reached Codex"))

    assert send(request, headers={"Origin": "https://other.example"})[0] == 403
    assert send(request, headers={"Host": "other.example", "Origin": "http://other.example"})[0] == 403
    assert send(request, headers={"Origin": "null"})[0] == 403
    assert send(request, headers={"Content-Type": "text/plain"})[0] == 415
    assert send(b"{}", headers={"Content-Length": str(MAX_CHAT_BODY + 1)})[0] == 413
    assert send(b"\xff")[0] == 400
    assert send(b"{" * 5000)[0] == 400
    assert send([])[0] == 400
    assert send({**request, "message": "x" * 4001})[0] == 400
    assert send({**request, "history": request["history"] * 7})[0] == 400
    assert send({**request, "history": [{"role": "system", "text": "act"}]})[0] == 400
    assert send({**request, "context": {**request["context"], "pattern_slot": False}})[0] == 400


def test_chat_edits_only_captured_steps_at_the_displayed_value(studio, monkeypatch):
    transport, send = studio
    baseline = transport.read_blob("pattern", 0)
    request = _request(transport)
    request["context"]["steps"] = {"A": {"BD": {"5": baseline[164]}}}

    def codex(prompt, tools, tool, *, instructions):
        assert json.loads(prompt) == request
        assert "pattern_edit_step" in {spec["name"] for spec in tools}
        edit = {"slot": 0, "variation": "A", "instrument": "BD", "step": 5,
                "velocity": 0, "expect": baseline[164]}
        assert not tool("pattern_edit_step", {**edit, "slot": 1})["ok"]
        assert not tool("pattern_edit_step", {**edit, "step": 6})["ok"]
        assert not tool("pattern_edit_step", {**edit, "expect": 80})["ok"]
        assert tool("pattern_edit_step", edit)["ok"]
        assert tool("pattern_edit_step", {**edit, "expect": 0, "velocity": 80})["ok"]
        return "Set the step to velocity 80."

    monkeypatch.setattr(studio_chat, "run_codex", codex)
    status, body = send(request)
    assert status == 200
    assert [edit["after"] for edit in body["pattern_edits"]] == [0, 80]
    assert len(body["errors"]) == 3
    assert body["needs_refresh"] is False
    expected = bytearray(baseline)
    expected[164] = 80
    assert transport.read_blob("pattern", 0) == expected
