"""TR-6S SysEx over the ALSA sequencer, alongside existing MIDI routes."""

from __future__ import annotations

import fcntl
import os
import re
import subprocess
import tempfile
import time
from dataclasses import dataclass
from pathlib import Path
from typing import TypedDict

from . import config
from .kit import REC_BASE, REC_STRIDE, TRACKS
from .transport import (
    BLOB_SIZES, DATA_OFFSETS, DT1, GET_OFFSETS, MAX_SLOT, RQ1, SEND_OFFSETS, UTILITY,
    TEMP_CURRENT_KIT, TEMP_CURRENT_PATTERN,
    TransportError, checksum, decode7, encode7, make_sysex, offset_address, pack7, unpack7,
)


@dataclass(frozen=True)
class KitParameter:
    address: int
    record_offset: int
    label: str
    group: str = "instrument"
    bias: int = 0
    raw_max: int = 255

    def blob_offset(self, track: str) -> int:
        return REC_BASE + REC_STRIDE * TRACKS.index(track) + self.record_offset


KIT_PARAMETERS = {
    "tune": KitParameter(0x04, 2, "Tune", bias=128),
    "decay": KitParameter(0x06, 3, "Decay"),
    "level": KitParameter(0x08, 4, "Level"),
    "gain": KitParameter(0x0A, 5, "Gain (raw)", raw_max=170),
    "pan": KitParameter(0x0C, 6, "Pan (raw)", group="mix"),
    "reverb_send": KitParameter(0x0E, 7, "Reverb Send", group="mix"),
    "delay_send": KitParameter(0x10, 8, "Delay Send", group="mix"),
}
KIT_EDIT_PARAMETERS = tuple(KIT_PARAMETERS)


class KitEditResult(TypedDict):
    slot: int
    track: str
    parameter: str
    before: int
    after: int
    changed: bool


class KitValueConflict(TransportError):
    def __init__(self, target: str, actual: int, expected: int):
        self.actual = actual
        self.expected = expected
        super().__init__(f"{target} is {actual}, expected {expected}. No edit was sent")


class KitVerificationError(TransportError):
    pass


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


def _pattern_transfer_file(slot: int, blob: bytes) -> bytes:
    track = bytearray()
    messages = [
        (0, make_sysex(DT1, offset_address(UTILITY, SEND_OFFSETS["pattern"]),
                       encode7(slot, 4) + encode7(1, 4)))
    ]
    position = 0
    delay = 550
    while position < len(blob):
        remaining = len(blob) - position
        size = min(max(DATA_OFFSETS), 1 << (remaining.bit_length() - 1))
        address = offset_address(UTILITY, decode7(DATA_OFFSETS[size]))
        messages.append((delay, make_sysex(DT1, address, pack7(blob[position:position + size]))))
        position += size
        delay = 50

    for delta, message in messages:
        event = message[1:]
        track += _variable_length(delta) + b"\xF0" + _variable_length(len(event)) + event
    track += _variable_length(250) + b"\xFF\x2F\0"
    # At the SMF default tempo, 500 ticks per quarter gives one millisecond per tick.
    header = b"MThd\0\0\0\x06\0\0\0\x01\x01\xF4MTrk"
    return header + len(track).to_bytes(4, "big") + track


class SequencerTransport:
    pattern_step_writes = True

    def __init__(self, port: str | None = None, *, receive_port: str | None = None):
        self.port = port or find_port()
        self.receive_port = receive_port or self.port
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
                ["stdbuf", "-oL", "aseqdump", "-p", self.receive_port],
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
        self._play_midi_file(_midi_file(message))

    def _play_midi_file(self, data: bytes, *, end_delay: int | None = None):
        command = ["aplaymidi", "-p", self.port]
        if end_delay is not None:
            command.extend(("-d", str(end_delay)))
        with tempfile.TemporaryDirectory(prefix="tr6s-midi-") as directory:
            path = Path(directory) / "request.mid"
            path.write_bytes(data)
            result = subprocess.run([*command, str(path)],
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
                if (expected is not None and message[8:11] == b"\x50\0\x01"
                        and message[11] <= 10):
                    size = 1 << message[11]
                    payload = message[12:-2]
                    if len(payload) != size + (size + 6) // 7 or len(out) + size > expected:
                        raise TransportError("invalid pattern/kit/system bulk reply size")
                    out += unpack7(payload)
                    if len(out) == expected:
                        return bytes(out)
            if not messages:
                time.sleep(0.005)
        raise TransportError(f"incomplete reply: {len(out)} of {expected} bytes")

    def utility(self, offset: int) -> bytes:
        return self._exchange((0x50, 0, 0, offset), b"\0", None, timeout=3)

    def read_current_slot(self, kind: str, timeout: float = 3.0) -> int:
        addresses = {"kit": TEMP_CURRENT_KIT, "pattern": TEMP_CURRENT_PATTERN}
        if kind not in addresses:
            raise ValueError("current slot kind must be kit or pattern")
        address = addresses[kind]
        reply_header = make_sysex(DT1, address, (0,))[:8]
        self._messages()
        self._send(make_sysex(RQ1, address, encode7(1, 4)))
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            for message in self._messages():
                if (len(message) == 15
                        and message[:8] == reply_header
                        and message[8:12] == bytes(address)
                        and message[12] <= MAX_SLOT
                        and message[-1] == 0xF7
                        and checksum(message[8:-2]) == message[-2]):
                    return message[12]
            time.sleep(0.005)
        raise TransportError(f"no matching current {kind} reply")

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

    def _transfer_pattern(self, slot: int, blob: bytes) -> None:
        if type(slot) is not int or not 0 <= slot <= MAX_SLOT:
            raise ValueError(f"pattern slot must be 0..{MAX_SLOT}")
        if len(blob) != BLOB_SIZES["pattern"]:
            raise ValueError(f"pattern blob must be {BLOB_SIZES['pattern']} bytes")
        if self.utility(0x10) != b"\0":
            raise TransportError("stop TR-6S playback before a pattern transfer")
        self._play_midi_file(_pattern_transfer_file(slot, blob), end_delay=0)
        self._messages()

    def _write_kit_parameter(self, slot: int, track: str, field: KitParameter,
                             value: int):
        self._send(make_sysex(DT1, (0x10, slot, 0x10 + TRACKS.index(track), field.address),
                              divmod(value, 16)))

    def edit_kit(self, slot: int, track: str, parameter: str, value: int, *,
                 expect: int | None = None) -> KitEditResult:
        """Set one raw kit parameter and verify the edit by reading its slot."""
        if not 0 <= slot <= MAX_SLOT:
            raise ValueError(f"kit slot must be 0..{MAX_SLOT}")
        if track not in TRACKS:
            raise ValueError(f"unknown TR-6S track {track!r}")
        if parameter not in KIT_PARAMETERS:
            raise ValueError(f"editable kit parameters: {', '.join(KIT_EDIT_PARAMETERS)}")
        field = KIT_PARAMETERS[parameter]
        if not 0 <= value <= field.raw_max:
            raise ValueError(f"{parameter} value must be in raw range 0..{field.raw_max}")
        if expect is not None and not 0 <= expect <= 255:
            raise ValueError("expected kit parameter value must be a raw byte in 0..255")
        offset = field.blob_offset(track)
        baseline = self.read_blob("kit", slot)
        original = baseline[offset]
        target = f"kit slot {slot} {track} {parameter}"
        if expect is not None and original != expect:
            raise KitValueConflict(target, original, expect)
        result: KitEditResult = {"slot": slot, "track": track, "parameter": parameter,
                                 "before": original, "after": value, "changed": original != value}
        if original == value:
            return result

        try:
            self._write_kit_parameter(slot, track, field, value)
            observed = self.read_blob("kit", slot)
        except (OSError, subprocess.SubprocessError, TransportError) as error:
            raise KitVerificationError(
                f"could not confirm {target} after attempting {original} → {value}. "
                f"Inspect the kit to see its current value. {error}"
            ) from error

        other_changes = [i for i, (old, new) in enumerate(zip(baseline, observed))
                         if i != offset and old != new]
        if observed[offset] != value or other_changes:
            extra = f" Other changed byte offsets: {other_changes}." if other_changes else ""
            raise KitVerificationError(
                f"could not verify {target}. Before: {original}, requested: {value}, "
                f"observed: {observed[offset]}.{extra}"
            )
        return result
