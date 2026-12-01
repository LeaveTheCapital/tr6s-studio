"""Test and restore a one-step edit in a disposable TR-6S pattern slot."""

from __future__ import annotations

import argparse
import hashlib
import os
import re
import subprocess
from pathlib import Path

from tr6s.device import panel_to_slot
from tr6s.pattern import CAPTURED_VELOCITY_OFFSETS
from tr6s.sequencer import SequencerTransport
from tr6s.transport import TransportError


STEP_OFFSET = CAPTURED_VELOCITY_OFFSETS["A", "BD", 5]


def _save(path: Path, blob: bytes) -> None:
    with path.open("xb") as capture:
        capture.write(blob)
        capture.flush()
        os.fsync(capture.fileno())


def verify_transfer(transport: SequencerTransport, slot: int, directory: Path) -> tuple[int, int]:
    baseline = transport.read_blob("pattern", slot)
    backup = directory / "before.bin"
    _save(backup, baseline)
    if transport.read_blob("pattern", slot) != baseline:
        raise TransportError(f"the two baseline reads differ. No write was sent. Backup: {backup}")

    original = baseline[STEP_OFFSET]
    changed = 0 if original else 80
    expected = bytearray(baseline)
    expected[STEP_OFFSET] = changed
    intended = bytes(expected)
    _save(directory / "intended.bin", intended)
    print(f"Saved {backup}, SHA-256 {hashlib.sha256(baseline).hexdigest()}", flush=True)

    observed = None
    try:
        transport._transfer_pattern(slot, intended)
        observed = transport.read_blob("pattern", slot)
        _save(directory / "after.bin", observed)
        if observed != intended:
            offsets = [index for index, pair in enumerate(zip(intended, observed)) if pair[0] != pair[1]]
            raise TransportError(f"edit readback differed at {len(offsets)} offsets: {offsets[:12]}")
    finally:
        try:
            if observed != baseline:
                transport._transfer_pattern(slot, baseline)
            restored = transport.read_blob("pattern", slot)
            _save(directory / "restored.bin", restored)
            if restored != baseline:
                raise TransportError("restore readback did not match the original pattern")
        except (OSError, subprocess.SubprocessError, TransportError) as error:
            raise TransportError(f"could not verify restoration. Original saved at {backup}: {error}") from error
        print(f"Restored all {len(baseline):,} bytes", flush=True)
    return original, changed


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--disposable-slot", required=True, help="approved disposable panel pattern such as 8-16")
    parser.add_argument("--backup-dir", required=True, type=Path, help="new directory for raw captures")
    args = parser.parse_args()
    panel = re.fullmatch(r"([1-8])-(0?[1-9]|1[0-6])", args.disposable_slot)
    if panel is None:
        parser.error("the disposable slot must be a panel number from 1-01 to 8-16")
    slot = panel_to_slot(*(int(part) for part in panel.groups()))
    try:
        args.backup_dir.mkdir(parents=True, exist_ok=False)
        with SequencerTransport() as transport:
            before, after = verify_transfer(transport, slot, args.backup_dir)
    except (OSError, subprocess.SubprocessError, TransportError) as error:
        parser.exit(1, f"{error}\n")
    print(f"Verified pattern {args.disposable_slot} A BD step 5 at byte {STEP_OFFSET}: {before} to {after}")


if __name__ == "__main__":
    main()
