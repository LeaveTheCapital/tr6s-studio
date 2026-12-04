"""Capture bounded current-slot RQ1 replies from both TR-6S ALSA ports."""

import argparse
import json
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path

from tr6s.sequencer import _midi_file, find_port
from tr6s.transport import DT1, RQ1, checksum, make_sysex


ADDRESSES = (("pattern", (1, 0, 0, 1)), ("kit", (1, 0, 0, 0)))
CAPTURE = None


def record(event, **data):
    line = {"time": time.time(), "event": event, **data}
    with CAPTURE.open("a") as output:
        output.write(json.dumps(line) + "\n")
    print(json.dumps(line), flush=True)


def drain(process, partial):
    try:
        chunk = os.read(process.stdout.fileno(), 65536)
    except BlockingIOError:
        return partial
    partial += chunk.decode(errors="replace")
    lines = partial.split("\n")
    for line in lines[:-1]:
        if line.strip():
            record("incoming_alsa_line", line=line)
    return lines[-1]


def validate_capture(path):
    events = [json.loads(line) for line in path.read_text().splitlines()]
    requests = [event for event in events if event["event"] == "outgoing_request"]
    sends = [event for event in events if event["event"] == "send_result"]
    replies = []
    for event in events:
        if event["event"] != "incoming_alsa_line":
            continue
        match = re.search(r"\bF0(?: [0-9A-F]{2})+ F7\b", event["line"])
        if match:
            replies.append((event["line"].split()[0], bytes.fromhex(match.group())))
    if len(requests) != 4 or len(sends) != 4 or len(replies) != 4:
        raise RuntimeError("expected four requests, sends, and replies")
    for request, send, (source, reply) in zip(requests, sends, replies):
        address = dict(ADDRESSES)[request["field"]]
        expected_request = make_sysex(RQ1, address, (0, 0, 0, 1))
        if (request["raw"] != expected_request.hex(" ").upper()
                or send["port"] != request["port"]
                or send["field"] != request["field"]
                or send["returncode"] != 0
                or source != request["port"].split(":")[0] + ":1"
                or reply[:8] != make_sysex(DT1, address, (0,))[:8]
                or reply[8:12] != bytes(address)
                or len(reply) != 15
                or checksum(reply[8:-2]) != reply[-2]):
            raise RuntimeError(f"invalid {request['field']} reply from {source}: {reply.hex(' ')}")
    print(json.dumps({"verified_replies": len(replies),
                      "sources": [source for source, _ in replies],
                      "values": [reply[12] for _, reply in replies]}))


def main():
    global CAPTURE
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", type=Path, help="new JSONL capture file")
    parser.add_argument("--check", action="store_true", help="validate an existing capture")
    args = parser.parse_args()
    if args.check:
        validate_capture(args.output)
        return
    CAPTURE = args.output
    with CAPTURE.open("x"):
        pass
    send_port = find_port()
    client, port = send_port.split(":")
    if port != "0":
        raise RuntimeError(f"expected TR-6S MIDI 1 at port 0, found {send_port}")
    ports = (send_port, f"{client}:1")
    reader = subprocess.Popen(["stdbuf", "-oL", "aseqdump", "-p", ",".join(ports)],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    os.set_blocking(reader.stdout.fileno(), False)
    partial = ""
    try:
        time.sleep(0.2)
        if reader.poll() is not None:
            raise RuntimeError(reader.stderr.read().decode(errors="replace"))
        record("reader_ready", ports=ports)
        with tempfile.TemporaryDirectory(prefix="tr6s-rq1-") as directory:
            path = Path(directory) / "request.mid"
            for port in ports:
                for name, address in ADDRESSES:
                    request = make_sysex(RQ1, address, (0, 0, 0, 1))
                    path.write_bytes(_midi_file(request))
                    partial = drain(reader, partial)
                    record("outgoing_request", port=port, field=name,
                           raw=request.hex(" ").upper())
                    sent = subprocess.run(["aplaymidi", "-p", port, str(path)],
                                          capture_output=True, text=True, timeout=5)
                    record("send_result", port=port, field=name, returncode=sent.returncode,
                           stderr=sent.stderr.strip())
                    deadline = time.monotonic() + 2.0
                    while time.monotonic() < deadline:
                        partial = drain(reader, partial)
                        time.sleep(0.01)
        partial = drain(reader, partial)
    finally:
        reader.terminate()
        reader.wait(timeout=2)
        record("reader_exit", returncode=reader.returncode)
    validate_capture(CAPTURE)


if __name__ == "__main__":
    main()
