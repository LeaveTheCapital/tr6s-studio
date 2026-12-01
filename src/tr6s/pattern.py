"""
Layer 2 — TR-6S pattern blob.

Panel diffs verify pattern tempo (16..17, little-endian tenths of a BPM),
kit reference (18, one-based), all four scale codes (19), shuffle (32,
offset binary), the raw variation selection, and individual step bytes in
variations A, B, and H, plus the sub-step and probability bytes for SD step 5 in A.
Motion captures in variation A verify Tune for BD
and OH step 1 and SD step 5, and Decay and CTRL for BD step 1 and SD step 5.
Variation B also verifies Tune for SD step 5.
The full step and motion layouts remain provisional.

Candidate layout, inherited from the TR-8S (docs/PROTOCOL.md):

    0..15    name
    144 + blk*2436            variation block, blk 0..9
      +4 + track*64 + step*4  4 bytes per step
        instrument tracks 0..10 : byte 0 = velocity (TR-8S order, 11 tracks)
        motion lanes 12..22     : 0 = tune, 1 = decay, 2 = ctrl, 3 = presence mask
"""

from __future__ import annotations

import struct
from dataclasses import dataclass, field

TRACKS = ["BD", "SD", "LT", "HC", "CH", "OH"]
VARIATIONS = "ABCDEFGH"

SIZE = 24504
HEADER = 144
BLOCK = 2436
NBLOCKS = 10
TRACK_BASE = 4
TRACK_STRIDE = 64
STEP_STRIDE = 4
STEPS = 16

OFF_NAME = slice(0, 16)
OFF_TEMPO = 16
OFF_KIT = 18
OFF_SCALE = 19
OFF_SHUFFLE = 32
OFF_VARIATION_SELECTION = 48
OFF_FLAM_SPACING = 72
OFF_SCATTER_TYPE = 73
OFF_SCATTER_DEPTH = 74
OFF_MASTER_PROBABILITY = 115

VERIFIED_HEADER_OFFSETS = {
    **dict.fromkeys(range(OFF_NAME.start, OFF_NAME.stop), "name"),
    OFF_TEMPO: "tempo",
    OFF_TEMPO + 1: "tempo",
    OFF_KIT: "kit",
    OFF_SCALE: "scale",
    OFF_SHUFFLE: "shuffle",
    OFF_FLAM_SPACING: "flam_spacing",
    OFF_SCATTER_TYPE: "scatter_type",
    OFF_SCATTER_DEPTH: "scatter_depth",
    OFF_MASTER_PROBABILITY: "master_probability",
}

# Inherited TR-8S instrument order, used for labels at unverified offsets.
CANDIDATE_TR8S_TRACKS = [
    "BD", "SD", "LT", "MT", "HT", "RS", "HC", "CH", "OH", "CC", "RC",
]
CAPTURED_VELOCITY_OFFSETS = {
    ("A", "BD", 5): 164,
    ("A", "SD", 3): 220,
    ("A", "LT", 3): 284,
    ("A", "HC", 3): 348,
    ("A", "CH", 16): 464,
    ("A", "OH", 3): 476,
    ("A", "OH", 4): 480,
    ("B", "SD", 5): 2664,
    ("B", "OH", 3): 2912,
    ("H", "OH", 3): 17528,
}

VERIFIED_RAW_OFFSETS = {
    OFF_VARIATION_SELECTION: "variation_selection",
    49: "A_last_step_raw",
    50: "B_last_step_raw",
    57: "BD_last_step_raw",
    58: "SD_last_step_raw",
    59: "LT_last_step_raw",
    60: "HC_last_step_raw",
    61: "CH_last_step_raw",
    62: "OH_last_step_raw",
    70: "track_last_step_override_mask",
    113: "accent_level",
    144: "A_accent_steps_01_08",
    145: "A_accent_steps_09_16",
    229: "A_SD_step04_sub_step",
    230: "A_SD_step04_probabilities",
    916: "A_BD_motion_step00_tune",
    917: "A_BD_motion_step00_decay",
    918: "A_BD_motion_step00_ctrl",
    919: "A_BD_motion_step00_mask",
    996: "A_SD_motion_step04_tune",
    997: "A_SD_motion_step04_decay",
    998: "A_SD_motion_step04_ctrl",
    999: "A_SD_motion_step04_mask",
    1236: "A_OH_motion_step00_tune",
    1239: "A_OH_motion_step00_mask",
    2581: "B_accent_steps_09_16",
    3432: "B_SD_motion_step04_tune",
    3435: "B_SD_motion_step04_mask",
    **{offset: f"{variation}_{track}_step{step - 1:02d}_velocity"
       for (variation, track, step), offset in CAPTURED_VELOCITY_OFFSETS.items()},
}

SCALES = {"8T": 0, "16T": 1, "16": 2, "32": 3}
SCALE_NAMES = {v: k for k, v in SCALES.items()}

VELOCITY = {"X": 112, "x": 100, "o": 55}
MOTION_TUNE_LANE_BASE = 12
MASK_TUNE = 0x80
MASK_CTRL = 0x09


def _char_for(v: int) -> str:
    if v >= 112:
        return "X"
    if v >= 90:
        return "x"
    if v:
        return "o"
    return "."


class PatternError(ValueError):
    pass


def candidate_field(offset: int) -> str | None:
    """TR-8S label for one pattern byte, or None when the layout names nothing.

    These labels are hypotheses for a differential capture. They are not
    verified TR-6S fields.
    """
    if offset < 0 or offset >= SIZE:
        return None
    if offset < HEADER:
        return None
    block, within = divmod(offset - HEADER, BLOCK)
    if within < TRACK_BASE:
        return None
    track, along = divmod(within - TRACK_BASE, TRACK_STRIDE)
    step, byte = divmod(along, STEP_STRIDE)
    if step >= STEPS or track < 0:
        return None
    variation = VARIATIONS[block] if block < len(VARIATIONS) else f"block{block}"
    if track < len(CANDIDATE_TR8S_TRACKS):
        part = ("velocity", "byte1", "byte2", "byte3")[byte]
        return f"{variation}_{CANDIDATE_TR8S_TRACKS[track]}_step{step:02d}_{part}"
    motion = track - MOTION_TUNE_LANE_BASE
    if 0 <= motion < len(CANDIDATE_TR8S_TRACKS):
        part = ("tune", "decay", "ctrl", "mask")[byte]
        return f"{variation}_{CANDIDATE_TR8S_TRACKS[motion]}_motion_step{step:02d}_{part}"
    return None


def _hex_bytes(values: list[int]) -> str:
    return " ".join(f"{value:02X}" for value in values)


@dataclass
class Pattern:
    """A TR-6S pattern blob."""

    raw: bytearray = field(repr=False)

    def __post_init__(self):
        if len(self.raw) != SIZE:
            raise PatternError(f"pattern blob is {len(self.raw)} bytes, expected {SIZE}")
        self.raw = bytearray(self.raw)

    @classmethod
    def from_bytes(cls, blob: bytes) -> "Pattern":
        return cls(bytearray(blob))

    def to_bytes(self) -> bytes:
        return bytes(self.raw)

    def copy(self) -> "Pattern":
        return Pattern(bytearray(self.raw))

    # ------------------------------------------------------------- header

    @property
    def name(self) -> str:
        return bytes(self.raw[OFF_NAME]).decode("ascii", "replace").rstrip()

    @name.setter
    def name(self, value: str):
        self.raw[OFF_NAME] = value[:16].ljust(16).encode("ascii", "replace")

    @property
    def tempo(self) -> float:
        return struct.unpack_from("<H", self.raw, OFF_TEMPO)[0] / 10.0

    @tempo.setter
    def tempo(self, bpm: float):
        if not 40.0 <= bpm <= 300.0:
            raise PatternError(f"tempo {bpm} out of range 40..300")
        struct.pack_into("<H", self.raw, OFF_TEMPO, int(round(bpm * 10)))

    @property
    def kit(self) -> int:
        """0-based kit index (the panel shows this + 1)."""
        return self.raw[OFF_KIT] - 1

    @kit.setter
    def kit(self, index: int):
        if not 0 <= index <= 127:
            raise PatternError(f"kit index {index} out of range 0..127")
        self.raw[OFF_KIT] = index + 1

    @property
    def scale(self) -> str:
        return SCALE_NAMES.get(self.raw[OFF_SCALE], str(self.raw[OFF_SCALE]))

    @scale.setter
    def scale(self, value: str):
        if value not in SCALES:
            raise PatternError(f"scale must be one of {sorted(SCALES)}")
        self.raw[OFF_SCALE] = SCALES[value]

    @property
    def shuffle(self) -> int:
        return self.raw[OFF_SHUFFLE] - 0x80

    @shuffle.setter
    def shuffle(self, amount: int):
        raise PatternError("TR-6S shuffle editing is disabled")

    # ------------------------------------------------------------ offsets

    @staticmethod
    def _blk(variation) -> int:
        if isinstance(variation, int):
            blk = variation
        else:
            v = str(variation).upper()
            if v not in VARIATIONS:
                raise PatternError(f"variation must be one of {VARIATIONS}")
            blk = VARIATIONS.index(v)
        if not 0 <= blk < NBLOCKS:
            raise PatternError(f"variation block {blk} out of range")
        return blk

    @classmethod
    def _step_offset(cls, blk: int, track: int, step: int) -> int:
        raise PatternError("TR-6S step blob offsets are not verified")
        return (HEADER + blk * BLOCK + TRACK_BASE
                + track * TRACK_STRIDE + step * STEP_STRIDE)

    @classmethod
    def _inst_offset(cls, blk: int, inst: str, step: int) -> int:
        if inst not in TRACKS:
            raise PatternError(f"unknown instrument {inst!r}; expected one of {TRACKS}")
        return cls._step_offset(blk, TRACKS.index(inst), step)

    @classmethod
    def _motion_offset(cls, blk: int, inst: str, step: int) -> int:
        if inst not in TRACKS:
            raise PatternError(f"unknown instrument {inst!r}")
        return cls._step_offset(blk, MOTION_TUNE_LANE_BASE + TRACKS.index(inst), step)

    # -------------------------------------------------------------- steps

    def preview_velocities(self) -> dict[str, dict[str, list[int]]]:
        """Read the six velocity lanes using the layout inferred from panel captures."""
        variations = {}
        for block, variation in enumerate(VARIATIONS):
            start = HEADER + block * BLOCK + TRACK_BASE
            lanes = {}
            for index, track in enumerate(TRACKS):
                lane = start + index * TRACK_STRIDE
                lanes[track] = list(self.raw[lane:lane + TRACK_STRIDE:STEP_STRIDE])
            variations[variation] = lanes
        return variations

    def get_steps(self, variation, inst: str) -> str:
        blk = self._blk(variation)
        return "".join(_char_for(self.raw[self._inst_offset(blk, inst, s)])
                       for s in range(STEPS))

    def set_steps(self, variation, inst: str, pattern: str):
        """`pattern` is up to 16 characters of X (accent), x, o (ghost) or . """
        blk = self._blk(variation)
        if len(pattern) > STEPS:
            raise PatternError(f"{len(pattern)} steps; a variation holds {STEPS}")
        bad = set(pattern) - set("Xxo.")
        if bad:
            raise PatternError(f"illegal step characters {sorted(bad)}; use X x o .")
        for s in range(STEPS):
            ch = pattern[s] if s < len(pattern) else "."
            self.raw[self._inst_offset(blk, inst, s)] = VELOCITY.get(ch, 0)

    def clear_variation(self, variation):
        blk = self._blk(variation)
        for track in range(len(TRACKS)):
            for s in range(STEPS):
                o = self._step_offset(blk, track, s)
                self.raw[o] = 0
        for inst in TRACKS:
            for s in range(STEPS):
                o = self._motion_offset(blk, inst, s)
                self.raw[o] = self.raw[o + 2] = self.raw[o + 3] = 0

    def variation_summary(self, variation) -> dict:
        blk = self._blk(variation)
        out = {}
        for inst in TRACKS:
            steps = self.get_steps(blk, inst)
            if steps.strip("."):
                out[inst] = steps
        return out

    # ------------------------------------------------------------- motion

    def set_motion(self, variation, inst: str, step: int,
                   tune: int | None = None, ctrl: int | None = None):
        """
        Write per-step motion. `tune` is -128..127 (fine), `ctrl` is the raw
        CTRL byte. The presence mask must be set or the step is ignored.
        """
        blk = self._blk(variation)
        o = self._motion_offset(blk, inst, step)
        mask = self.raw[o + 3]
        if tune is not None:
            if not -128 <= tune <= 127:
                raise PatternError("tune must be -128..127")
            self.raw[o] = (tune + 128) & 0xFF
            mask |= MASK_TUNE
        if ctrl is not None:
            self.raw[o + 2] = ctrl & 0xFF
            mask |= MASK_CTRL
        self.raw[o + 3] = mask

    def get_motion(self, variation, inst: str, step: int) -> dict:
        blk = self._blk(variation)
        o = self._motion_offset(blk, inst, step)
        mask = self.raw[o + 3]
        return {
            "tune": self.raw[o] - 128 if mask & MASK_TUNE else None,
            "ctrl": self.raw[o + 2] if mask & MASK_CTRL else None,
            "mask": mask,
        }

    def clear_motion(self, variation, inst: str, step: int | None = None):
        """Clear motion on one step, or on every step when `step` is None."""
        blk = self._blk(variation)
        steps = range(STEPS) if step is None else [step]
        for s in steps:
            if not 0 <= s < STEPS:
                raise PatternError(f"step {s} out of range 0..{STEPS - 1}")
            o = self._motion_offset(blk, inst, s)
            self.raw[o] = self.raw[o + 2] = self.raw[o + 3] = 0

    # --------------------------------------------------------------- info

    def describe(self) -> dict:
        return {
            "name": self.name,
            "tempo": self.tempo,
            "kit": self.kit,
            "kit_panel": self.kit + 1,
            "scale": self.scale,
            "variations_unmapped": True,
        }

    def inspect(self) -> dict:
        """Report confirmed raw bytes and provisional TR-8S interpretations."""
        tempo_raw = struct.unpack_from("<H", self.raw, OFF_TEMPO)[0]
        kit_raw = self.raw[OFF_KIT]
        scale_raw = self.raw[OFF_SCALE]
        return {
            "verified": {
                "name": {
                    "offset": OFF_NAME.start,
                    "length": OFF_NAME.stop - OFF_NAME.start,
                    "value": self.name,
                },
                "tempo": {
                    "offset": OFF_TEMPO,
                    "length": 2,
                    "raw": tempo_raw,
                    "bpm": self.tempo,
                },
                "kit": {
                    "offset": OFF_KIT,
                    "length": 1,
                    "raw": kit_raw,
                    "index": self.kit,
                    "panel": kit_raw,
                },
                "scale": {
                    "offset": OFF_SCALE,
                    "length": 1,
                    "raw": scale_raw,
                    "value": SCALE_NAMES.get(scale_raw),
                },
                "shuffle": {
                    "offset": OFF_SHUFFLE,
                    "length": 1,
                    "raw": self.raw[OFF_SHUFFLE],
                    "value": self.shuffle,
                },
                "flam_spacing": {
                    "offset": OFF_FLAM_SPACING,
                    "length": 1,
                    "raw": self.raw[OFF_FLAM_SPACING],
                },
                "scatter_type": {
                    "offset": OFF_SCATTER_TYPE,
                    "length": 1,
                    "raw": self.raw[OFF_SCATTER_TYPE],
                },
                "scatter_depth": {
                    "offset": OFF_SCATTER_DEPTH,
                    "length": 1,
                    "raw": self.raw[OFF_SCATTER_DEPTH],
                },
                "master_probability": {
                    "offset": OFF_MASTER_PROBABILITY,
                    "length": 1,
                    "raw": self.raw[OFF_MASTER_PROBABILITY],
                },
                **{
                    field: {"offset": offset, "raw": self.raw[offset]}
                    for offset, field in VERIFIED_RAW_OFFSETS.items()
                },
            },
            "candidates": {
                "source": "TR-8S pattern step geometry.",
                "not_verified": {
                    "steps": "not verified",
                    "variations": "not verified",
                    "motion": "not verified",
                    "step_geometry": {
                        "status": "not verified",
                        "inherited_from": "TR-8S",
                        "header_bytes": HEADER,
                        "block_bytes": BLOCK,
                        "blocks": NBLOCKS,
                        "variation_blocks": "A-H = blocks 0-7",
                        "later_blocks": (
                            "blocks 8-9 are unnamed here; TR-8S research calls "
                            "them candidate fill-ins"
                        ),
                        "track_order": list(CANDIDATE_TR8S_TRACKS),
                        "track_note": (
                            "Candidate labels use inherited TR-8S order. "
                            "The verified step offsets fit the compact TR-6S "
                            "order BD SD LT HC CH OH. "
                            "Track index 11, between the instruments and the "
                            "motion lanes, has no candidate name."
                        ),
                        "step_stride": STEP_STRIDE,
                        "steps": STEPS,
                        "instrument_bytes": ["velocity", "byte1", "byte2", "byte3"],
                        "motion_lane_base": MOTION_TUNE_LANE_BASE,
                        "motion_bytes": ["tune", "decay", "ctrl", "mask"],
                        "motion_note": (
                            "BD and OH step 1 in A confirm Tune and its 0x80 "
                            "presence bit in motion lanes 1 and 6. BD step 1 "
                            "in A confirms Decay at byte 1 with presence bit 0x40 "
                            "and CTRL at byte 2 with mask 0x06 for Attack. "
                            "SD step 5 in A confirms CTRL at byte 2 with "
                            "mask 0x02 for ReverbSend and 0x03 for DelaySend. "
                            "Adding Tune to ReverbSend on SD step 5 sets "
                            "the Tune bit, producing mask 0x82. Adding Decay "
                            "sets 0x40 and produces mask 0xC2. The SD step 5 "
                            "Tune value and mask in B are 2436 bytes after A."
                        ),
                    },
                },
            },
        }

    def diff(self, other: "Pattern") -> list[dict]:
        """Changed ranges, labelled with verified or candidate fields.

        Consecutive changed bytes that share a label become one range, in
        offset order. A byte the layout does not name has both field names
        null. `verified_field` is null for every current candidate.
        """
        ranges: list[dict] = []
        current: dict | None = None
        for offset, (before, after) in enumerate(zip(self.raw, other.raw)):
            if before == after:
                if current is not None:
                    ranges.append(_finish_range(current))
                    current = None
                continue
            verified = (
                VERIFIED_HEADER_OFFSETS.get(offset) or VERIFIED_RAW_OFFSETS.get(offset)
            )
            candidate = None if verified else candidate_field(offset)
            if (current is not None and current["end"] == offset
                    and current["verified_field"] == verified
                    and current["candidate_field"] == candidate):
                current["end"] = offset + 1
                current["before"].append(before)
                current["after"].append(after)
                continue
            if current is not None:
                ranges.append(_finish_range(current))
            current = {
                "offset": offset,
                "end": offset + 1,
                "before": [before],
                "after": [after],
                "verified_field": verified,
                "candidate_field": candidate,
            }
        if current is not None:
            ranges.append(_finish_range(current))
        return ranges


def _finish_range(current: dict) -> dict:
    before = current["before"]
    after = current["after"]
    return {
        "offset": current["offset"],
        "length": current["end"] - current["offset"],
        "before": before,
        "after": after,
        "before_hex": _hex_bytes(before),
        "after_hex": _hex_bytes(after),
        "verified_field": current["verified_field"],
        "candidate_field": current["candidate_field"],
    }
