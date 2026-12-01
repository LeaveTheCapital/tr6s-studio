"""Checks for the measured TR-6S transport and parameter layout."""

import io
import json
import unittest
from contextlib import redirect_stdout
from unittest.mock import patch

from tr6s.cli import main
from tr6s.kit import Kit, KitError
from tr6s.pattern import Pattern, PatternError
from tr6s.sequencer import SequencerTransport
from tr6s.tools import ToolError, call
from tr6s.transport import (BLOB_SIZES, DT1, MODEL_TR6S, Transport,
                            TransportError, checksum, encode7, make_sysex,
                            unpack7)


class TR6SPortTests(unittest.TestCase):
    def test_tr6s_sysex_frame(self):
        message = make_sysex(DT1, (0x50, 0, 0, 0x41), encode7(0, 4) + encode7(1, 4))
        self.assertEqual(message, bytes.fromhex(
            "F0 41 10 00 00 00 6D 12 50 00 00 41 00 00 00 00 00 00 00 01 6E F7"
        ))
        self.assertEqual(MODEL_TR6S, (0, 0, 0, 0x6D))
        self.assertEqual(checksum(message[8:-2]), message[-2])


    def test_measured_blob_sizes_and_write_guard(self):
        self.assertEqual(BLOB_SIZES, {"system": 752, "pattern": 24504, "kit": 1312})
        transport = Transport()
        with self.assertRaisesRegex(TransportError, "bulk writes are disabled"):
            transport.send_blob("pattern", 0, bytes(24504))
        with self.assertRaisesRegex(TransportError, "commits are disabled"):
            transport.commit("kit", 0)
        with self.assertRaisesRegex(TransportError, "not verified"):
            transport.read_blob("tone", 0)


    def test_7bit_unpacking(self):
        self.assertEqual(unpack7(bytes([0b00000101, 0, 1, 2, 3])),
                         bytes([128, 1, 130, 3]))

    def test_blob_models_keep_unverified_offsets_hidden(self):
        pattern = Pattern.from_bytes(b"TEST PATTERN    " + bytes(24504 - 16))
        self.assertEqual(pattern.name, "TEST PATTERN")
        self.assertTrue(pattern.describe()["variations_unmapped"])
        with self.assertRaisesRegex(PatternError, "not verified"):
            pattern.get_steps("A", "BD")
        kit = Kit.from_bytes(b"TEST KIT        " + bytes(1312 - 16))
        self.assertEqual(kit.name, "TEST KIT")
        with self.assertRaisesRegex(KitError, "not verified"):
            kit.get("BD", "tune")

    def test_sequencer_continuation_does_not_insert_client_number(self):
        transport = SequencerTransport(port="24:0")
        self.assertIsNone(transport._parse_line(
            " 24:0   System exclusive   7 bytes  F0 41 10"))
        message = transport._parse_line(
            " 24:0   System exclusive   00 00 6D F7")
        self.assertEqual(message, bytes.fromhex("F0 41 10 00 00 6D F7"))

    def test_edit_kit_cli_sends_an_addressed_decay_value_and_reports_readback(self):
        before = bytes(1312)
        after = bytearray(before)
        after[651] = 141  # OH Decay
        transport = SequencerTransport(port="24:0")
        output = io.StringIO()
        with patch("tr6s.cli.SequencerTransport") as opener, redirect_stdout(output):
            opener.return_value.__enter__.return_value = transport
            with patch.object(transport, "read_blob", side_effect=[before, bytes(after)]) as read:
                with patch.object(transport, "_send") as send:
                    self.assertEqual(main(["edit-kit", "7", "oh", "decay", "141"]), 0)
            self.assertEqual([call.args for call in read.call_args_list], [("kit", 7)] * 2)
            send.assert_called_once_with(bytes.fromhex(
                "F0 41 10 00 00 00 6D 12 10 07 15 06 08 0D 39 F7"
            ))
        self.assertEqual(json.loads(output.getvalue()), {
            "slot": 7, "track": "OH", "parameter": "decay",
            "before": 0, "after": 141, "changed": True,
        })

    def test_equal_value_or_failed_expectation_does_not_write(self):
        transport = SequencerTransport(port="24:0")
        with patch.object(transport, "read_blob", return_value=bytes(1312)):
            with patch.object(transport, "_send") as send:
                self.assertFalse(transport.edit_kit(0, "BD", "tune", 0)["changed"])
                with self.assertRaisesRegex(TransportError, "expected 7. No edit was sent"):
                    transport.edit_kit(0, "BD", "tune", 1, expect=7)
        send.assert_not_called()

    def test_kit_tools_use_panel_values_and_undo_without_bulk_history(self):
        baseline = bytearray(1312)
        baseline[:16] = b"FM House".ljust(16)
        baseline[390] = 124
        kit = baseline.copy()
        wire = SequencerTransport(port="24:0")

        def send(message):
            self.assertEqual(message[8:12], bytes((0x10, 30, 0x10, 0x04)))
            kit[390] = message[12] * 16 + message[13]

        with (patch("tr6s.tools.kit.SequencerTransport") as opener,
              patch("tr6s.tools._core.device", side_effect=AssertionError("raw MIDI opened")),
              patch.object(wire, "read_blob", side_effect=lambda kind, slot: bytes(kit)),
              patch.object(wire, "_send", side_effect=send) as writes):
            opener.return_value.__enter__.return_value = wire
            read = call("kit.read_parameters", {"slot": 30})
            self.assertEqual((read["panel"], read["name"]), (31, "FM House"))
            self.assertEqual(list(read["tracks"]), ["BD", "SD", "LT", "HC", "CH", "OH"])
            self.assertEqual(read["tracks"]["BD"]["tune"], -4)
            target = {"slot": 30, "instrument": "BD", "parameter": "tune"}
            edited = call("kit.edit_parameter", {**target, "value": 0, "expect": -4})
            self.assertEqual((edited["before"], edited["after"], kit[390]), (-4, 0, 128))
            with self.assertRaisesRegex(ToolError, "No edit was sent"):
                call("kit.edit_parameter", {**target, "value": 1, "expect": -4})
            call("kit.edit_parameter", {**target, "value": edited["before"], "expect": edited["after"]})
            self.assertEqual(kit, baseline)
            self.assertEqual(writes.call_count, 2)

    def test_readback_rejects_an_unrelated_change(self):
        before = bytes(1312)
        after = bytearray(before)
        after[390] = 129  # BD Tune
        after[392] = 3    # BD Level
        transport = SequencerTransport(port="24:0")
        with patch.object(transport, "read_blob", side_effect=[before, bytes(after)]):
            with patch.object(transport, "_send") as send:
                with self.assertRaisesRegex(TransportError, r"observed: 129.*\[392\]"):
                    transport.edit_kit(0, "BD", "tune", 129)
        send.assert_called_once()

    def test_new_kit_parameters_read_and_restore_the_addressed_byte(self):
        cases = (
            ("SD", "level", 444, (0x11, 0x08), 254, 255),
            ("BD", "gain", 393, (0x10, 0x0A), 81, 80),
            ("LT", "pan", 498, (0x12, 0x0C), 127, 126),
            ("HC", "reverb_send", 551, (0x13, 0x0E), 252, 255),
            ("OH", "delay_send", 656, (0x15, 0x10), 224, 223),
        )
        for track, parameter, offset, address, original, changed in cases:
            with self.subTest(parameter=parameter):
                before = bytearray(1312)
                before[offset] = original
                after = before.copy()
                after[offset] = changed
                wire = SequencerTransport(port="24:0")
                request = {"slot": 30, "instrument": track, "parameter": parameter}
                with (patch("tr6s.tools.kit.SequencerTransport") as opener,
                      patch.object(wire, "read_blob", side_effect=map(bytes, (
                          before, before, after, after, before,
                      ))), patch.object(wire, "_send") as send):
                    opener.return_value.__enter__.return_value = wire
                    read = call("kit.read_parameters", {"slot": 30})
                    self.assertEqual(read["tracks"][track][parameter], original)
                    edited = call("kit.edit_parameter", {
                        **request, "value": changed, "expect": original,
                    })
                    self.assertEqual((edited["before"], edited["after"]), (original, changed))
                    call("kit.edit_parameter", {
                        **request, "value": edited["before"], "expect": edited["after"],
                    })
                self.assertEqual([entry.args[0] for entry in send.call_args_list], [
                    make_sysex(DT1, (0x10, 30, *address), divmod(raw, 16))
                    for raw in (changed, original)
                ])

    def test_gain_rejects_values_above_its_raw_range(self):
        request = {"slot": 30, "instrument": "BD", "parameter": "gain",
                   "value": 171, "expect": 81}
        with patch("tr6s.tools.kit.SequencerTransport") as transport:
            with self.assertRaisesRegex(ToolError, "0 to 170"):
                call("kit.edit_parameter", request)
        transport.assert_not_called()
