import json
from functools import partial
from http.server import ThreadingHTTPServer
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

import pytest

from tr6s.mcp_server import Server
from tr6s.offline import OfflineTransport
from tr6s.sequencer import SequencerTransport
from tr6s.server import VerifiedStudioHandler
from tr6s.tools import ToolError, available_studio_tools, call as call_tool


def test_offline_studio_reads_edits_and_undoes_through_http():
    transport = OfflineTransport()
    baseline = transport.read_blob("kit", 0)
    pattern_baseline = transport.read_blob("pattern", 0)
    handler = partial(VerifiedStudioHandler, transport=transport)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()

        def call(name, **args):
            payload = json.dumps({"name": name, "args": args}).encode()
            request = Request(f"http://127.0.0.1:{server.server_port}/api/tool", payload,
                              {"Content-Type": "application/json"})
            try:
                response = urlopen(request, timeout=3)
            except HTTPError as error:
                response = error
            with response:
                return response.status, json.load(response)

        try:
            with urlopen(f"http://127.0.0.1:{server.server_port}/api/current-pattern", timeout=3) as response:
                assert json.load(response) == {"slot": 0, "panel": "1-01"}
            with urlopen(f"http://127.0.0.1:{server.server_port}/api/tools", timeout=3) as response:
                assert "pattern.edit_step" in {tool["name"] for tool in json.load(response)}
            status, body = call("pattern.read_preview", slot="1-01")
            assert status == 200
            pattern = body["result"]
            assert pattern["panel"] == "1-01"
            assert list(pattern["velocities"]) == list("ABCDEFGH")
            a = pattern["velocities"]["A"]
            h = pattern["velocities"]["H"]
            assert list(a) == list(h) == ["BD", "SD", "LT", "HC", "CH", "OH"]
            assert all(len(steps) == 16 for rows in (a, h) for steps in rows.values())
            assert a != h
            assert pattern["editable_steps"]["A"]["BD"] == [5]

            step = {"slot": 0, "variation": "A", "instrument": "BD", "step": 5}
            before_step = a["BD"][4]
            status, body = call("pattern.edit_step", **step, velocity=0, expect=before_step)
            assert status == 200
            assert body["result"] == {"slot": 0, "variation": "A", "track": "BD", "step": 5,
                                      "before": before_step, "after": 0, "changed": True}
            expected_pattern = bytearray(pattern_baseline)
            expected_pattern[164] = 0
            assert transport.read_blob("pattern", 0) == expected_pattern
            status, body = call("pattern.edit_step", **step, velocity=80, expect=before_step)
            assert status == 400
            assert "No edit was sent" in body["error"]
            assert transport.read_blob("pattern", 0) == expected_pattern
            assert call("pattern.edit_step", **step, velocity=before_step, expect=0)[0] == 200
            assert transport.read_blob("pattern", 0) == pattern_baseline

            slot = pattern["kit"] - 1
            status, body = call("kit.read_parameters", slot=slot)
            assert status == 200
            kit = body["result"]
            assert kit["panel"] == pattern["kit"]
            before = kit["tracks"]["BD"]["tune"]
            target = {"slot": slot, "instrument": "BD", "parameter": "tune"}
            status, body = call("kit.edit_parameter", **target, value=before + 1, expect=before)
            assert status == 200
            edit = body["result"]
            assert (edit["before"], edit["after"], edit["changed"]) == (before, before + 1, True)
            expected = bytearray(baseline)
            expected[390] += 1
            assert transport.read_blob("kit", slot) == expected

            status, body = call("kit.edit_parameter", **target, value=before + 2, expect=before)
            assert status == 400
            assert f"BD Tune is {before + 1}, expected {before}. No edit was sent" in body["error"]
            assert transport.read_blob("kit", slot) == expected

            status, body = call("kit.edit_parameter", **target, value=edit["before"], expect=edit["after"])
            assert status == 200
            assert body["result"]["after"] == before
            assert transport.read_blob("kit", slot) == baseline
        finally:
            server.shutdown()
            thread.join()


def test_unverified_transport_never_advertises_or_writes_pattern_steps(monkeypatch):
    monkeypatch.setattr(SequencerTransport, "pattern_step_writes", False)
    transport = OfflineTransport()
    transport.pattern_step_writes = False
    baseline = transport.read_blob("pattern", 0)
    assert all("pattern.edit_step" not in available_studio_tools(mode) for mode in (None, transport))
    result = Server().handle({"method": "tools/list", "id": 1})
    assert "pattern_edit_step" not in {tool["name"] for tool in result["result"]["tools"]}
    args = {"slot": 0, "variation": "A", "instrument": "BD", "step": 5,
            "velocity": 0, "expect": baseline[164]}
    for mode in (None, transport):
        with pytest.raises(ToolError, match="pattern step writes are unavailable"):
            call_tool("pattern.edit_step", args, transport=mode)
    assert transport.read_blob("pattern", 0) == baseline


def test_pattern_edit_keeps_prewrite_backup_when_readback_differs(tmp_path, monkeypatch):
    monkeypatch.setenv("TR6S_DATA", str(tmp_path))
    transport = OfflineTransport()
    baseline = transport.read_blob("pattern", 0)

    def transfer(slot, blob):
        unexpected = bytearray(blob)
        unexpected[165] ^= 1
        transport._blobs["pattern", slot] = bytes(unexpected)

    monkeypatch.setattr(transport, "_transfer_pattern", transfer)
    args = {"slot": 0, "variation": "A", "instrument": "BD", "step": 5,
            "velocity": 0, "expect": baseline[164]}
    with pytest.raises(ToolError, match="pattern read-back differs") as error:
        call_tool("pattern.edit_step", args, transport=transport)
    backup, = (tmp_path / "pattern-backups").glob("pattern-1-01-*.bin")
    assert str(backup) in str(error.value)
    assert backup.read_bytes() == baseline
