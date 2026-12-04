"""Checks for behavior recovered from the installed TR Editor data."""

import pytest

from tr6s.tones import editor_tone_name
from tr6s.transport import RQ1, Transport, TransportError, make_sysex


def test_current_pattern_read_uses_rq1_and_accepts_only_matching_reply():
    transport = Transport(path="fake")
    sent = []
    reply = make_sysex(0x12, (1, 0, 0, 1), (0,))
    transport.send = sent.append
    transport.drain = lambda: None
    transport._take = lambda: reply
    assert transport.read_current_slot("pattern") == 0
    assert sent == [make_sysex(RQ1, (1, 0, 0, 1), (0, 0, 0, 1))]


def test_current_pattern_rejects_wrong_address():
    transport = Transport(path="fake")
    transport.send = lambda message: None
    transport.drain = lambda: None
    transport._take = lambda: make_sysex(0x12, (1, 0, 0, 0), (0,))
    with pytest.raises(TransportError):
        transport.read_current_slot("pattern", timeout=0.001)


def test_editor_tone_names_include_captured_and_new_acb_names():
    assert editor_tone_name(1)["name"] == "808 Bass2"
    assert editor_tone_name(6)["name"] == "808 Low Tom"
    assert editor_tone_name(152)["name"] == "FM Kick Model"
