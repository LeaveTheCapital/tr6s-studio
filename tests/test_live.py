from tr6s.live import _TransportState, _choose_sources
from tr6s.transport import DT1, TEMP_CURRENT_PATTERN, make_sysex

PORTS = """client 24: 'TR-6S' [type=kernel,card=2]
    0 'TR-6S MIDI 1    '
    1 'TR-6S MIDI 2    '
client 30: 'Elektron Tonverk' [type=kernel,card=3]
    1 'Tonverk MIDI 2 '
    0 'Tonverk MIDI 1 '
client 131: 'Clock test' [type=user]
    0 'Test source    '
"""


def feedback(address, data, port="24:1"):
    return f"{port}   System exclusive           {make_sysex(DT1, address, data).hex(' ')}"


def test_selects_one_clock_and_keeps_roland_feedback():
    sources = _choose_sources(PORTS, None)
    assert sources.addresses() == "30:0,24:1"
    assert sources.clock.name == "Tonverk MIDI 1"
    sources = _choose_sources(PORTS, "131:0")
    assert sources.addresses() == "131:0,24:1"
    sources = _choose_sources(PORTS.split("client 30:")[0], None)
    assert sources.addresses() == "24:0,24:1"
    assert _choose_sources(PORTS, "50:0").addresses() == "24:1"


def test_clock_start_stop_continue_and_timeout():
    state = _TransportState(sources=_choose_sources(PORTS, None))
    assert state.snapshot(0)["playing"] is None
    state.receive(" 30:0   Start", 10)
    for pulse in range(1, 25):
        timestamp = 10 + pulse / 48
        state.receive(" 24:0   Clock", timestamp)
        state.receive(" 30:0   Clock", timestamp)
    assert state.snapshot(0) == {
        "playing": True, "clock": True, "bpm": 120.0, "step": None, "pulse": 24,
        "pattern": None, "pattern_revision": 0, "source": "Tonverk MIDI 1", "revision": 0,
    }
    state.receive(" 30:0   Stop", 11)
    state.receive(" 30:0   Clock", 11.01)
    assert state.snapshot(0)["playing"] is False
    state.receive(" 30:0   Continue", 11.02)
    state.receive(" 30:0   Clock", 11.03)
    assert state.snapshot(0)["pulse"] == 25
    state.expire(14)
    expired = state.snapshot(0)
    assert expired["playing"] is None
    assert expired["clock"] is False
    assert expired["pulse"] is None


def test_continue_without_start_does_not_invent_position():
    state = _TransportState(sources=_choose_sources(PORTS, None))
    state.receive("30:0 Continue", 10)
    state.receive("30:0 Clock", 10.1)
    assert state.snapshot(0)["playing"] is True
    assert state.snapshot(0)["pulse"] is None


def test_stopped_read_fills_unknown_without_overriding_transport():
    state = _TransportState(sources=_choose_sources(PORTS, None))
    state.seed_stopped()
    assert state.snapshot(0)["playing"] is False
    state.receive("30:0 Start", 10)
    state.seed_stopped()
    assert state.snapshot(0)["playing"] is True
    assert state.snapshot(0)["pulse"] == 0


def test_observed_roland_start_step_tempo_and_stop():
    state = _TransportState(sources=_choose_sources(PORTS, None))
    state.receive(" 24:1   System exclusive           F0 41 10 00 00 00 6D 12 01 00 00 08 01 76 F7", 10)
    running = state.snapshot(0)
    assert running["playing"] is True
    assert running["step"] is None
    state.receive(" 24:1   System exclusive           F0 41 10 00 00 00 6D 12 01 00 00 39 00 05 07 08 32 F7", 10.1)
    state.receive(" 24:1   System exclusive           F0 41 10 00 00 00 6D 12 01 00 00 07 06 72 F7", 10.2)
    assert state.snapshot(0)["step"] == 6
    assert state.snapshot(0)["bpm"] == 140.0
    assert state.snapshot(0)["clock"] is False
    state.expire(13)
    assert state.snapshot(0)["step"] is None
    assert state.snapshot(0)["playing"] is None
    state.receive(" 24:1   System exclusive           F0 41 10 00 00 00 6D 12 01 00 00 08 00 77 F7", 13.1)
    state.expire(30)
    assert state.snapshot(0)["playing"] is False


def test_pattern_follows_checksummed_state_from_midi_two():
    state = _TransportState(sources=_choose_sources(PORTS, None))
    for event in (
        " 24:0   Program change          9, program 5",
        feedback(TEMP_CURRENT_PATTERN, [8], "30:0"),
        feedback(TEMP_CURRENT_PATTERN, [8]).replace("76 f7", "75 f7"),
    ):
        state.receive(event, 10)
        assert state.snapshot(0)["pattern"] is None
    state.receive(feedback(TEMP_CURRENT_PATTERN, [8]), 11)
    state.receive(feedback(TEMP_CURRENT_PATTERN, [8]), 12)
    assert state.snapshot(0)["pattern"] == 8
    assert state.snapshot(0)["pattern_revision"] == 1
    state.receive(feedback(TEMP_CURRENT_PATTERN, [0]), 13)
    assert state.snapshot(0)["pattern"] == 0
    assert state.snapshot(0)["pattern_revision"] == 2
