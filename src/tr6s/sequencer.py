"""TR-6S SysEx over the ALSA sequencer, alongside existing MIDI routes."""

from __future__ import annotations

import fcntl
import os
import re
import subprocess
import tempfile
import time
from pathlib import Path
from typing import TypedDict

from . import config
from .kit import DECAY_RAW_OFFSETS, TRACKS, TUNE_RAW_OFFSETS
from .transport import BLOB_SIZES, DT1, GET_OFFSETS, MAX_SLOT, TransportError, checksum, encode7, make_sysex, unpack7


_KIT_EDIT_FIELDS = {
    "tune": (0x04, TUNE_RAW_OFFSETS),
    "decay": (0x06, DECAY_RAW_OFFSETS),
}
KIT_EDIT_PARAMETERS = tuple(_KIT_EDIT_FIELDS)


class KitEditResult(TypedDict):
    slot: int
    track: str
    parameter: str
    before: int
    after: int
    changed: bool


def find_port() -> str:
    override = os.environ.get("TR6S_SEQ_PORT")
    if override:
        return override
    result = subprocess.run(["aconnect", "-l"], capture_output=True, text=True, check=True)
    client = None
    for line in result.stdout.splitlines():
        match = re.match(r"client\s+(\d+):\s+'([^']+)'", line)
        if match:
            client = int(match[1]) if "TR-6S" in match[2].upper() else None
            continue
        match = re.match(r"\s+(\d+)\s+'([^']+)'", line)
        if client is not None and match and "MIDI 1" in match[2].upper():
            return f"{client}:{int(match[1])}"
    raise TransportError("TR-6S MIDI 1 sequencer port not found")


def _variable_length(value: int) -> bytes:
    out = bytearray((value & 0x7F,))
    value >>= 7
    while value:
        out.insert(0, 0x80 | (value & 0x7F))
        value >>= 7
    return bytes(out)


def _midi_file(message: bytes) -> bytes:
    event = message[1:]
    track = b"\0\xF0" + _variable_length(len(event)) + event + b"\0\xFF\x2F\0"
    return b"MThd\0\0\0\x06\0\0\0\x01\0\x60MTrk" + len(track).to_bytes(4, "big") + track


class SequencerTransport:
    def __init__(self, port: str | None = None):
        self.port = port or find_port()
        self.process = None
        self._text = ""
        self._pending = bytearray()

    def __enter__(self):
        self._session_lock = (config.data_dir() / "sequencer.lock").open("a")
        try:
            # Bulk replies do not identify their slot. Keep the full edit and
            # its readback together, even across CLI and Studio processes.
            fcntl.flock(self._session_lock, fcntl.LOCK_EX)
            self.process = subprocess.Popen(
                ["stdbuf", "-oL", "aseqdump", "-p", self.port],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            )
            os.set_blocking(self.process.stdout.fileno(), False)
            time.sleep(0.05)
            if self.process.poll() is not None:
                raise TransportError(self.process.stderr.read().decode(errors="replace").strip())
        except BaseException:
            self.__exit__()
            raise
        return self

    def __exit__(self, *_):
        try:
            if self.process is not None:
                self.process.terminate()
                try:
                    self.process.wait(timeout=1)
                except subprocess.TimeoutExpired:
                    self.process.kill()
                    self.process.wait()
                finally:
                    self.process.stdout.close()
                    self.process.stderr.close()
                    self.process = None
        finally:
            self._session_lock.close()

    def _send(self, message: bytes):
        with tempfile.TemporaryDirectory(prefix="tr6s-midi-") as directory:
            path = Path(directory) / "request.mid"
            path.write_bytes(_midi_file(message))
            result = subprocess.run(["aplaymidi", "-p", self.port, str(path)],
                                    capture_output=True, text=True, timeout=10)
        if result.returncode:
            raise TransportError((result.stderr or result.stdout).strip())

    def _messages(self):
        try:
            chunk = os.read(self.process.stdout.fileno(), 65536)
        except BlockingIOError:
            return []
        if not chunk:
            return []
        self._text += chunk.decode(errors="replace")
        lines = self._text.split("\n")
        self._text = lines.pop()
        messages = []
        for line in lines:
            message = self._parse_line(line)
            if message is not None:
                messages.append(message)
        return messages

    def _parse_line(self, line: str) -> bytes | None:
        if "System exclusive" not in line:
            return None
        # Remove aseqdump's client:port prefix before searching for hex bytes.
        line = line.split("System exclusive", 1)[1]
        if not self._pending:
            start = re.search(r"\bF0\b", line, re.IGNORECASE)
            if not start:
                return None
            line = line[start.start():]
        for token in re.findall(r"\b[0-9A-Fa-f]{2}\b", line):
            byte = int(token, 16)
            self._pending.append(byte)
            if byte == 0xF7:
                message = bytes(self._pending)
                self._pending.clear()
                return message
        return None

    def _exchange(self, address: tuple[int, ...], data: bytes, expected: int | None,
                  timeout: float = 30.0) -> bytes:
        self._messages()  # drain stale reply text
        self._send(make_sysex(DT1, address, data))
        out = bytearray()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            messages = self._messages()
            for message in messages:
                if (len(message) < 15 or message[:3] != b"\xF0\x41\x10"
                        or message[3:7] != b"\0\0\0\x6D" or message[7] != DT1
                        or checksum(message[8:-2]) != message[-2]):
                    continue
                if expected is None and message[8:12] == bytes(address):
                    return message[12:-2]
                if expected is not None and message[8:11] == b"\x50\0\x01":
                    out += unpack7(message[12:-2])
                    if len(out) >= expected:
                        return bytes(out[:expected])
            if not messages:
                time.sleep(0.005)
        raise TransportError(f"incomplete reply: {len(out)} of {expected} bytes")

    def utility(self, offset: int) -> bytes:
        return self._exchange((0x50, 0, 0, offset), b"\0", None, timeout=3)

    def info(self) -> dict:
        version = self.utility(0x13).decode("ascii", "replace")
        playing = self.utility(0x10)[0]
        return {"port": self.port, "version": version[:4],
                "revision": version[4:8], "playing": bool(playing)}

    def read_blob(self, kind: str, slot: int) -> bytes:
        if kind not in BLOB_SIZES:
            raise TransportError(f"{kind} bulk read is not verified on TR-6S")
        if self.utility(0x10)[0]:
            raise TransportError("stop TR-6S playback before a bulk read")
        return self._exchange((0x50, 0, 0, GET_OFFSETS[kind]),
                              bytes(encode7(slot, 4) + encode7(1, 4)),
                              BLOB_SIZES[kind])

    def edit_kit(self, slot: int, track: str, parameter: str, value: int, *,
                 expect: int | None = None) -> KitEditResult:
        """Set one raw kit parameter and verify the edit by reading its slot."""
        if not 0 <= slot <= MAX_SLOT:
            raise ValueError(f"kit slot must be 0..{MAX_SLOT}")
        if track not in TRACKS:
            raise ValueError(f"unknown TR-6S track {track!r}")
        if parameter not in _KIT_EDIT_FIELDS:
            raise ValueError(f"editable kit parameters: {', '.join(KIT_EDIT_PARAMETERS)}")
        if not 0 <= value <= 255 or (expect is not None and not 0 <= expect <= 255):
            raise ValueError("kit parameter values must be raw bytes in 0..255")

        address, offsets = _KIT_EDIT_FIELDS[parameter]
        offset = offsets[track]
        baseline = self.read_blob("kit", slot)
        original = baseline[offset]
        target = f"kit slot {slot} {track} {parameter}"
        if expect is not None and original != expect:
            raise TransportError(f"{target} is {original}, expected {expect}. No edit was sent")
        result: KitEditResult = {"slot": slot, "track": track, "parameter": parameter,
                                 "before": original, "after": value, "changed": original != value}
        if original == value:
            return result

        message = make_sysex(DT1, (0x10, slot, 0x10 + TRACKS.index(track), address),
                             divmod(value, 16))
        try:
            self._send(message)
            observed = self.read_blob("kit", slot)
        except (OSError, subprocess.SubprocessError, TransportError) as error:
            raise TransportError(
                f"could not confirm {target} after attempting {original} → {value}. "
                f"Inspect the kit to see its current value. {error}"
            ) from error

        other_changes = [i for i, (old, new) in enumerate(zip(baseline, observed))
                         if i != offset and old != new]
        if observed[offset] != value or other_changes:
            extra = f" Other changed byte offsets: {other_changes}." if other_changes else ""
            raise TransportError(
                f"could not verify {target}. Before: {original}, requested: {value}, "
                f"observed: {observed[offset]}.{extra}"
            )
        return result
