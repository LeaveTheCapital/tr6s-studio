"""Inspect the TR-6S and edit verified kit parameters."""

from __future__ import annotations

import argparse
import json
import subprocess
import sys
from pathlib import Path

from .kit import TRACKS, Kit
from .pattern import Pattern
from .sequencer import KIT_EDIT_PARAMETERS, SequencerTransport
from .transport import BLOB_SIZES, TransportError


def _slot(value: int, kind: str) -> int:
    top = 0 if kind == "system" else 127
    if not 0 <= value <= top:
        raise ValueError(f"{kind} slot must be 0..{top}")
    return value


def _raw_byte(value: str) -> int:
    raw = int(value)
    if not 0 <= raw <= 255:
        raise argparse.ArgumentTypeError("enter a raw value from 0 to 255")
    return raw


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(prog="tr6s", description=__doc__)
    commands = parser.add_subparsers(dest="command", required=True)

    commands.add_parser("info", help="read firmware and playing status")

    read = commands.add_parser("read-blob", help="save one raw bulk blob")
    read.add_argument("kind", choices=tuple(BLOB_SIZES))
    read.add_argument("slot", type=int, help="zero-based slot; system is 0")
    read.add_argument("output", type=Path, help="new output file")

    inspect = commands.add_parser("inspect-kit", help="inspect verified and candidate kit fields")
    inspect.add_argument("slot", type=int, help="zero-based kit slot")
    inspect.add_argument("--file", type=Path, help="inspect a saved blob instead of reading MIDI")

    diff = commands.add_parser("diff-kit", help="compare two saved kit blobs")
    diff.add_argument("before", type=Path)
    diff.add_argument("after", type=Path)

    edit = commands.add_parser("edit-kit", help="set one kit track parameter and verify it")
    edit.add_argument("slot", type=int, help="zero-based kit slot")
    edit.add_argument("track", type=str.upper, choices=TRACKS)
    edit.add_argument("parameter", choices=KIT_EDIT_PARAMETERS)
    edit.add_argument("value", type=_raw_byte, help="raw value from 0 to 255 (Gain: 0 to 170)")
    edit.add_argument("--expect", type=_raw_byte, help="require this raw value before editing")

    inspect_pattern = commands.add_parser(
        "inspect-pattern", help="inspect verified and candidate pattern fields")
    inspect_pattern.add_argument("slot", type=int, help="zero-based pattern slot")
    inspect_pattern.add_argument("--file", type=Path,
                                 help="inspect a saved blob instead of reading MIDI")

    diff_pattern = commands.add_parser(
        "diff-pattern", help="compare two saved pattern blobs")
    diff_pattern.add_argument("before", type=Path)
    diff_pattern.add_argument("after", type=Path)

    args = parser.parse_args(argv)
    try:
        if args.command == "info":
            with SequencerTransport() as transport:
                result = transport.info()
        elif args.command == "read-blob":
            _slot(args.slot, args.kind)
            with SequencerTransport() as transport:
                blob = transport.read_blob(args.kind, args.slot)
            if len(blob) != BLOB_SIZES[args.kind]:
                raise TransportError(f"incomplete {args.kind} read")
            with args.output.open("xb") as output:
                output.write(blob)
            result = {"kind": args.kind, "slot": args.slot,
                      "bytes": len(blob), "output": str(args.output)}
        elif args.command == "inspect-kit":
            _slot(args.slot, "kit")
            if args.file:
                blob = args.file.read_bytes()
                source = str(args.file)
            else:
                with SequencerTransport() as transport:
                    blob = transport.read_blob("kit", args.slot)
                source = "TR-6S MIDI 1"
            result = {"slot": args.slot, "source": source, **Kit.from_bytes(blob).inspect()}
        elif args.command == "diff-kit":
            before = Kit.from_bytes(args.before.read_bytes())
            after = Kit.from_bytes(args.after.read_bytes())
            changes = before.diff(after)
            result = {"before": str(args.before), "after": str(args.after),
                      "changed_bytes": len(changes), "changes": changes}
        elif args.command == "edit-kit":
            _slot(args.slot, "kit")
            with SequencerTransport() as transport:
                result = transport.edit_kit(args.slot, args.track, args.parameter,
                                            args.value, expect=args.expect)
        elif args.command == "inspect-pattern":
            _slot(args.slot, "pattern")
            if args.file:
                blob = args.file.read_bytes()
                source = str(args.file)
            else:
                with SequencerTransport() as transport:
                    blob = transport.read_blob("pattern", args.slot)
                source = "TR-6S MIDI 1"
            result = {"slot": args.slot, "source": source,
                      **Pattern.from_bytes(blob).inspect()}
        else:
            before = Pattern.from_bytes(args.before.read_bytes())
            after = Pattern.from_bytes(args.after.read_bytes())
            ranges = before.diff(after)
            result = {"before": str(args.before), "after": str(args.after),
                      "changed_bytes": sum(item["length"] for item in ranges),
                      "ranges": ranges}
        print(json.dumps(result, indent=2))
        return 0
    except (OSError, ValueError, TransportError, subprocess.SubprocessError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
