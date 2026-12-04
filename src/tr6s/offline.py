"""In-memory TR-6S blobs for the verified Studio."""

from threading import Lock

from .kit import Kit
from .pattern import (BLOCK, HEADER, OFF_SHUFFLE, STEP_STRIDE, TRACK_BASE,
                      TRACK_STRIDE, TRACKS, VARIATIONS, Pattern)
from .sequencer import KIT_PARAMETERS, KitParameter, SequencerTransport
from .transport import BLOB_SIZES, TransportError


def _fixture_pattern() -> bytes:
    pattern = Pattern.from_bytes(bytes(BLOB_SIZES["pattern"]))
    pattern.name = "Offline Demo"
    pattern.tempo = 124
    pattern.kit = 0
    pattern.scale = "16"
    pattern.raw[OFF_SHUFFLE] = 128

    hits = {
        "A": {
            "BD": (1, 5, 9, 13), "SD": (5, 13), "LT": (7, 15),
            "HC": (4, 12), "CH": (1, 3, 5, 7, 9, 11, 13, 15), "OH": (11,),
        },
        "H": {
            "BD": (1, 4, 9, 14), "SD": (5, 12, 13, 16), "LT": (3, 7, 15),
            "HC": (8, 16), "CH": (3, 7, 11, 15), "OH": (6, 10, 14),
        },
    }
    for variation, rows in hits.items():
        base = HEADER + VARIATIONS.index(variation) * BLOCK + TRACK_BASE
        for track, steps in rows.items():
            lane = base + TRACKS.index(track) * TRACK_STRIDE
            for step in steps:
                pattern.raw[lane + (step - 1) * STEP_STRIDE] = 112 if step % 4 == 1 else 80
    return pattern.to_bytes()


def _fixture_kit() -> bytes:
    kit = Kit.from_bytes(bytes(BLOB_SIZES["kit"]))
    kit.name = "Offline Kit"
    defaults = {"tune": 128, "decay": 128, "level": 224, "gain": 81,
                "pan": 128, "reverb_send": 0, "delay_send": 0}
    for track in TRACKS:
        for name, field in KIT_PARAMETERS.items():
            kit.raw[field.blob_offset(track)] = defaults[name]
    kit.raw[KIT_PARAMETERS["tune"].blob_offset("BD")] = 124
    return kit.to_bytes()


class OfflineTransport(SequencerTransport):
    pattern_step_writes = True

    def __init__(self):
        self._blobs = {("pattern", 0): _fixture_pattern(), ("kit", 0): _fixture_kit()}
        self._lock = Lock()

    def __enter__(self):
        self._lock.acquire()
        return self

    def __exit__(self, *_):
        self._lock.release()

    def read_blob(self, kind: str, slot: int) -> bytes:
        try:
            return self._blobs[kind, slot]
        except KeyError:
            raise TransportError(f"offline fixture has no {kind} in slot {slot}") from None

    def read_current_slot(self, kind: str, timeout: float = 3.0) -> int:
        if kind not in ("kit", "pattern"):
            raise ValueError("current slot kind must be kit or pattern")
        return 0

    def _write_kit_parameter(self, slot: int, track: str, field: KitParameter,
                             value: int):
        kit = bytearray(self.read_blob("kit", slot))
        kit[field.blob_offset(track)] = value
        self._blobs["kit", slot] = bytes(kit)

    def _transfer_pattern(self, slot: int, blob: bytes):
        self.read_blob("pattern", slot)
        self._blobs["pattern", slot] = blob
