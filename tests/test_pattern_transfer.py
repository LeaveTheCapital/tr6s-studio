import pytest

from scripts.verify_pattern_step_transfer import STEP_OFFSET, verify_transfer
from tr6s.sequencer import SequencerTransport, _pattern_transfer_file
from tr6s.transport import BLOB_SIZES, DT1, TransportError, checksum, decode7, make_sysex, pack7, unpack7


def events(midi):
    def number(index):
        value = 0
        while True:
            byte = midi[index]
            index += 1
            value = (value << 7) | (byte & 0x7F)
            if byte < 128:
                return value, index

    offset = 22
    while offset < len(midi):
        delay, offset = number(offset)
        if midi[offset:] == b"\xff\x2f\0":
            return
        assert midi[offset] == 0xF0
        length, offset = number(offset + 1)
        yield delay, b"\xf0" + midi[offset:offset + length]
        offset += length


def test_pattern_transfer_queues_exact_blob_without_commit():
    blob = bytes(range(256)) * 95 + bytes(range(184))
    assert len(blob) == BLOB_SIZES["pattern"]
    transfer = list(events(_pattern_transfer_file(78, blob)))
    assert len(transfer) == 30
    delay, init = transfer[0]
    assert delay == 0
    assert init[8:12] == bytes.fromhex("50 00 00 40")
    assert decode7(init[12:16]) == 78
    assert decode7(init[16:20]) == 1
    assert transfer[1][0] >= 550

    parts = []
    for _, message in transfer[1:]:
        assert message[8:11] == bytes.fromhex("50 00 01")
        assert message[-2] == checksum(message[8:-2])
        assert message[-1] == 0xF7
        chunk = unpack7(message[12:-2])
        assert len(chunk) == 1 << message[11]
        parts.append(chunk)
    assert [len(part) for part in parts] == [1024] * 23 + [512, 256, 128, 32, 16, 8]
    assert b"".join(parts) == blob


def test_pattern_transfer_refuses_to_send_during_playback(monkeypatch):
    transport = SequencerTransport("unused")
    monkeypatch.setattr(transport, "utility", lambda offset: b"\1")
    monkeypatch.setattr(transport, "_play_midi_file", lambda *_args, **_kw: pytest.fail("wrote pattern"))

    with pytest.raises(TransportError, match="stop TR-6S playback"):
        transport._transfer_pattern(78, bytes(BLOB_SIZES["pattern"]))


def test_pattern_readback_ignores_progress_and_accepts_exact_chunks(monkeypatch):
    transport = SequencerTransport("unused")
    replies = iter(([], [
        make_sysex(DT1, (0x50, 0, 1, 0x10), pack7(b"bad")),
        make_sysex(DT1, (0x50, 0, 1, 1), pack7(b"ab")),
        make_sysex(DT1, (0x50, 0, 1, 0), pack7(b"c")),
    ]))
    monkeypatch.setattr(transport, "_messages", lambda: next(replies))
    monkeypatch.setattr(transport, "_send", lambda message: None)

    assert transport._exchange((0x50, 0, 0, 0x41), bytes(8), 3) == b"abc"


@pytest.mark.parametrize("corrupt", [False, True])
def test_disposable_pattern_probe_restores_even_if_edit_does_not_match(tmp_path, corrupt):
    before = bytes(BLOB_SIZES["pattern"])

    class MemoryPattern:
        def __init__(self):
            self.blob = before
            self.writes = []

        def read_blob(self, kind, slot):
            assert (kind, slot) == ("pattern", 78)
            return self.blob

        def _transfer_pattern(self, slot, blob):
            assert slot == 78
            assert (tmp_path / "before.bin").read_bytes() == before
            self.writes.append(blob)
            self.blob = b"!" + blob[1:] if corrupt and len(self.writes) == 1 else blob

    transport = MemoryPattern()
    if corrupt:
        with pytest.raises(TransportError, match="edit readback differed at 1 offsets"):
            verify_transfer(transport, 78, tmp_path)
    else:
        assert verify_transfer(transport, 78, tmp_path) == (0, 80)

    expected = bytearray(before)
    expected[STEP_OFFSET] = 80
    assert transport.writes == [bytes(expected), before]
    assert (tmp_path / "restored.bin").read_bytes() == before
    assert transport.blob == before
