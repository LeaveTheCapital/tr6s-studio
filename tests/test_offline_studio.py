import json
from functools import partial
from http.server import ThreadingHTTPServer
from threading import Thread
from urllib.error import HTTPError
from urllib.request import Request, urlopen

from tr6s.offline import OfflineTransport
from tr6s.server import VerifiedStudioHandler


def test_offline_studio_reads_edits_and_undoes_through_http():
    transport = OfflineTransport()
    baseline = transport.read_blob("kit", 0)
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
