"""Passive TR-6S Studio feedback and a single MIDI clock source."""

from __future__ import annotations

import os
import re
import subprocess
import threading
import time
from collections import deque
from dataclasses import dataclass, field
from select import select
from typing import TypedDict

from .monitor import _clock_period
from .transport import DEFAULT_DEVICE_ID, DT1, MODEL_TR6S, ROLAND, TEMP_CURRENT_PATTERN, checksum

_STEP_ADDRESS = bytes((1, 0, 0, 7))
_PLAYING_ADDRESS = bytes((1, 0, 0, 8))
_TEMPO_ADDRESS = bytes((1, 0, 0, 0x39))
_PATTERN_ADDRESS = bytes(TEMP_CURRENT_PATTERN)
_SOURCE = re.compile(r"\d{1,3}:\d{1,3}")
_CLIENT = re.compile(r"^client (\d+): '([^']+)'")
_PORT = re.compile(r"^\s+(\d+) '([^']+)'")
_SOURCE_EXIT = re.compile(r"^\s*0:1\s+(?:Client exit\s+client (\d+)|Port exit\s+(\d+:\d+))")
_CLOCK_TIMEOUT = 2.0
_SCAN_INTERVAL = 2.0


class LiveSnapshot(TypedDict):
    playing: bool | None
    clock: bool
    bpm: float | None
    step: int | None
    pulse: int | None
    pattern: int | None
    pattern_revision: int
    source: str | None
    revision: int


@dataclass(frozen=True)
class _Port:
    address: str
    name: str


@dataclass(frozen=True)
class _Sources:
    clock: _Port | None = None
    feedback: _Port | None = None

    def addresses(self) -> str:
        return ",".join(dict.fromkeys(port.address for port in (self.clock, self.feedback) if port))


def _choose_sources(listing: str, clock_port: str | None) -> _Sources:
    client = None
    ports = {}
    tonverk = fallback = feedback = None
    for line in listing.splitlines():
        if match := _CLIENT.match(line):
            client = match.groups()
        elif client and (match := _PORT.match(line)):
            number, name = match.groups()
            address = f"{client[0]}:{number}"
            port = _Port(address, name.strip())
            ports[address] = port
            if client[1] == "TR-6S":
                if "MIDI 1" in port.name:
                    fallback = port
                elif "MIDI 2" in port.name:
                    feedback = port
            elif "Tonverk" in client[1] and (tonverk is None or "MIDI 1" in port.name):
                tonverk = port
    clock = ports.get(clock_port) if clock_port else tonverk or fallback
    return _Sources(clock, feedback)


def _device_feedback(event: str) -> tuple[bytes, bytes] | None:
    if not event.startswith("System exclusive "):
        return None
    try:
        message = bytes.fromhex(event.removeprefix("System exclusive "))
    except ValueError:
        return None
    if not 15 <= len(message) <= 18:
        return None
    if (message[:2] != bytes((0xF0, ROLAND))
            or not DEFAULT_DEVICE_ID <= message[2] <= DEFAULT_DEVICE_ID + 15
            or message[3:8] != bytes((*MODEL_TR6S, DT1))
            or message[-1] != 0xF7
            or any(byte > 127 for byte in message[8:-1])
            or checksum(message[8:-2]) != message[-2]):
        return None
    return message[8:12], message[12:-2]


@dataclass
class _TransportState:
    sources: _Sources = field(default_factory=_Sources)
    playing: bool | None = None
    pulse: int | None = None
    last_clock: float | None = None
    transport_at: float | None = None
    timings: deque[tuple[int, float]] = field(default_factory=lambda: deque(maxlen=145))
    clock_count: int = 0
    bpm: float | None = None
    step: int | None = None
    step_at: float | None = None
    device_playing: bool | None = None
    device_at: float | None = None
    device_tempo: float | None = None
    pattern: int | None = None
    pattern_revision: int = 0

    def receive(self, line: str, now: float) -> None:
        parts = line.split(maxsplit=1)
        if len(parts) != 2:
            return
        address, event = parts
        if self.sources.clock and address == self.sources.clock.address:
            self._receive_clock(event.split(maxsplit=1)[0], now)
        if self.sources.feedback and address == self.sources.feedback.address:
            report = _device_feedback(event)
            if report is not None:
                self._receive_feedback(*report, now)

    def _receive_clock(self, event: str, now: float) -> None:
        if event == "Clock":
            self.last_clock = now
            self.clock_count += 1
            self.timings.append((self.clock_count, now))
            period = _clock_period(self.timings)
            if period:
                bpm = 60 / (24 * period)
                if 20 <= bpm <= 400 and (self.bpm is None or abs(self.bpm - bpm) > 0.08):
                    self.bpm = round(bpm, 1)
            if self.playing and self.pulse is not None:
                self.pulse += 1
        elif event in ("Start", "Continue", "Stop"):
            self.playing = event != "Stop"
            self.transport_at = now
            if event == "Start":
                self.pulse = 0
            if event != "Continue":
                self.step = self.step_at = None

    def _receive_feedback(self, address: bytes, value: bytes, now: float) -> None:
        if address == _STEP_ADDRESS and len(value) == 1 and value[0] < 16:
            self.step, self.step_at = value[0], now
            self.device_playing, self.device_at = True, now
        elif address == _PLAYING_ADDRESS and value in (b"\0", b"\1"):
            self.device_playing, self.device_at = bool(value[0]), now
            if not self.device_playing:
                self.step = self.step_at = None
        elif address == _PATTERN_ADDRESS and len(value) == 1:
            if value[0] != self.pattern:
                self.pattern = value[0]
                self.pattern_revision += 1
        elif address == _TEMPO_ADDRESS and len(value) == 4 and all(byte < 16 for byte in value):
            tempo = int.from_bytes(bytes((value[0] << 4 | value[1],
                                         value[2] << 4 | value[3])), "big") / 10
            if 20 <= tempo <= 400:
                self.device_tempo = tempo

    def expire(self, now: float) -> None:
        if self.step_at is not None and now - self.step_at > _CLOCK_TIMEOUT:
            self.step = self.step_at = None
        if (self.device_playing and self.device_at is not None
                and now - self.device_at > _CLOCK_TIMEOUT):
            self.device_playing = self.device_at = None
        if self.last_clock is not None and now - self.last_clock > _CLOCK_TIMEOUT:
            self.last_clock = self.bpm = None
            self.timings.clear()
        if (self.playing and self.last_clock is None and self.transport_at is not None
                and now - self.transport_at > _CLOCK_TIMEOUT):
            self.playing = self.pulse = None

    def seed_stopped(self) -> None:
        if self.device_playing is None and self.playing is None:
            self.playing = False

    def snapshot(self, revision: int) -> LiveSnapshot:
        clock = self.last_clock is not None
        source = self.sources.clock if clock or self.transport_at is not None else self.sources.feedback
        playing = self.device_playing if self.device_playing is not None else self.playing
        return {
            "playing": playing,
            "clock": clock,
            "bpm": self.bpm if self.bpm is not None else self.device_tempo,
            "step": self.step,
            "pulse": self.pulse if playing and self.playing else None,
            "pattern": self.pattern,
            "pattern_revision": self.pattern_revision,
            "source": source.name if source else None,
            "revision": revision,
        }


class LiveMonitor:
    """Subscribe to ALSA feedback without sending MIDI to the rig."""

    def __init__(self, clock_port: str | None = None, on_change=None):
        if clock_port is not None and not _SOURCE.fullmatch(clock_port):
            raise ValueError("clock port must be an ALSA client:port address")
        self._clock_port = clock_port
        self._on_change = on_change
        self._stop = threading.Event()
        self._stopped_hint = threading.Event()
        self._thread: threading.Thread | None = None
        self._lock = threading.Lock()
        self._snapshot = _TransportState().snapshot(0)

    def snapshot(self) -> LiveSnapshot:
        with self._lock:
            return self._snapshot.copy()

    def start(self) -> None:
        if self._thread is None or not self._thread.is_alive():
            self._stop.clear()
            self._thread = threading.Thread(target=self._listen, name="tr6s-live", daemon=True)
            self._thread.start()

    def seed_stopped(self) -> None:
        """A completed stopped-only bulk read can establish the initial state."""
        if self.snapshot()["playing"] is None:
            self._stopped_hint.set()

    def close(self) -> None:
        self._stop.set()
        if self._thread is not None:
            self._thread.join()

    def _publish(self, state: _TransportState) -> None:
        with self._lock:
            observed = state.snapshot(self._snapshot["revision"])
            if observed == self._snapshot:
                return
            observed["revision"] += 1
            self._snapshot = observed
        if self._on_change is not None:
            self._on_change(observed.copy())

    def _discover(self) -> _Sources:
        try:
            result = subprocess.run(["aconnect", "-i"], check=True, capture_output=True,
                                    text=True, timeout=1, env={**os.environ, "LC_ALL": "C"})
        except (OSError, subprocess.SubprocessError):
            return _Sources()
        return _choose_sources(result.stdout, self._clock_port)

    def _listen(self) -> None:
        state = _TransportState(pattern_revision=self.snapshot()["pattern_revision"])
        while not self._stop.is_set():
            sources = self._discover()
            state = _TransportState(sources=sources, pattern_revision=state.pattern_revision)
            self._publish(state)
            addresses = sources.addresses()
            if addresses:
                try:
                    self._read_events(addresses, state)
                except OSError:
                    pass
            self._stop.wait(0.2 if addresses else _SCAN_INTERVAL)
        self._publish(_TransportState(pattern_revision=state.pattern_revision))

    def _read_events(self, addresses: str, state: _TransportState) -> None:
        selected = set(addresses.split(","))
        clients = {address.split(":")[0] for address in selected}
        subscriptions = addresses if "0:1" in selected else f"{addresses},0:1"
        with subprocess.Popen(["stdbuf", "-oL", "aseqdump", "-p", subscriptions],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                              env={**os.environ, "LC_ALL": "C"}) as process:
            try:
                assert process.stdout is not None
                fd = process.stdout.fileno()
                next_scan = time.monotonic() + _SCAN_INTERVAL
                partial = b""
                while not self._stop.is_set():
                    readable, _, _ = select([fd], [], [], 0.1)
                    now = time.monotonic()
                    state.expire(now)
                    if readable:
                        chunk = os.read(fd, 65536)
                        if not chunk:
                            return
                        *lines, partial = (partial + chunk).split(b"\n")
                        for line in lines:
                            event = line.decode("ascii", errors="replace")
                            exit_match = _SOURCE_EXIT.match(event)
                            if exit_match and (exit_match[1] in clients or exit_match[2] in selected):
                                return
                            state.receive(event, now)
                            self._publish(state)
                    if self._stopped_hint.is_set():
                        self._stopped_hint.clear()
                        state.seed_stopped()
                    self._publish(state)
                    if now >= next_scan:
                        if self._discover() != state.sources:
                            return
                        next_scan = time.monotonic() + _SCAN_INTERVAL
            finally:
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=1)
                    except subprocess.TimeoutExpired:
                        process.kill()
