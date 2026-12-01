# Porting TR-8S Studio SysEx discoveries to the TR-6S

This note records which parts of
[ideaCompany/tr8s-studio](https://github.com/ideaCompany/tr8s-studio) can be
carried over to the TR-6S, which parts were verified on the local TR-6S, and
which remain unsafe assumptions.

The browser port now uses the TR-6S sequencer path for six-track kit editing
and a read-only pattern preview. See the [Studio instructions](../README.md#use-tr-6s-studio)
for the supported controls and launch command. The protocol notes below record
the original transfer and offset tests.

Sources inspected:

- `ideaCompany/tr8s-studio` commit
  `a62ae22c5f7816a75db61722fc006c536d4f096b`, especially
  `docs/PROTOCOL.md`, `src/tr8s/transport.py`, `pattern.py`, and `kit.py`.
- `compuphonic/TR-8S-SysEx` commit
  `ad4c5d8ee8a2f18da3fe870b33e2677a6d228e5c`, especially Roland's captured
  address configuration in `js/Tr8s/Tr8sData.js` and its uses in
  `Tr8sDeviceController.js`.

Both upstream repositories use the MIT licence. This repository contains an
independent TR-6S adaptation, not copied Roland firmware or parameter data.

## Confirmed on TR-6S firmware 1.51 / revision 0BDE

The ordinary Roland framing is unchanged except for the model ID:

```text
F0 41 10 00 00 00 6D 12 <address x4> <data> <checksum> F7
                     ^^
                  TR-6S model
```

The following TR-8S utility protocol works on the TR-6S:

| Function | Address | Result |
|---|---|---|
| Playing status | `50 00 00 10` | Confirmed; one-byte status |
| Firmware version | `50 00 00 13` | Confirmed; returned `1.510BDE` |
| Get system | `50 00 00 31` | Confirmed; 752 unpacked bytes |
| Get pattern | `50 00 00 41` | Confirmed; 24,504 unpacked bytes |
| Get kit | `50 00 00 51` | Confirmed; 1,312 unpacked bytes |
| System lock | `50 00 00 11` | Confirmed; `01` locks and `00` unlocks |
| Display text | `50 00 00 12` | Confirmed visually; 32 ASCII bytes |

A bulk request is a **DT1**, not an RQ1, and its payload has two four-byte
7-bit integers: the zero-based index and count.

```text
DT1(get-kind, encode7(index, 4) + encode7(1, 4))
```

Replies arrive at `50 00 01 00` through `50 00 01 0A`. Each payload uses
Roland 7-bit packing: one header byte carries the high bits of the following
seven bytes.

Run the [read-only probe](../../oxi/tools/tr6s_bulk.py) from the sibling `oxi` checkout to keep the existing MIDI router running.

```sh
./tools/tr6s_bulk.py info
./tools/tr6s_bulk.py read system
./tools/tr6s_bulk.py read pattern 0 --output /tmp/tr6s-pattern-000.bin
./tools/tr6s_bulk.py read kit 0 --output /tmp/tr6s-kit-000.bin
```

## Blob lengths match; internal offsets still need checking

The TR-6S and TR-8S return the same lengths for these three blobs:

| Blob | TR-8S Studio | Measured TR-6S | Difference |
|---|---:|---:|---:|
| System | 752 | 752 | 0 |
| Pattern | 24,504 | 24,504 | 0 |
| Kit | 1,312 | 1,312 | 0 |

The earlier apparent TR-6S sizes of 754, 24,599, and 1,317 were a parser
error, not model-specific tails. `aseqdump` prefixes each 256-byte continuation
line with `24:0   System exclusive`; the parser treated the client number `24`
as a payload byte. A raw MIDI read received 752, 24,504, and 1,312 bytes. After
stripping the `aseqdump` prefix, independent ALSA sequencer reads returned
those same lengths. The previous extra bytes were inserted within packed
SysEx chunks; they were not transmitted by the TR-6S.

Matching lengths alone do not verify every field offset. The constants and
offsets in TR-8S Studio's `pattern.py` and `kit.py` must not be used for TR-6S
writes yet. In particular, do not assume:

- the TR-8S 144-byte pattern header and 2,436-byte variation blocks;
- the TR-8S kit instrument-record base of 388;
- the TR-8S 52-byte instrument-record stride;
- that the TR-8S track order maps onto the TR-6S six tracks;
- that a successful bulk transfer is harmless. Upstream found that even an
  uncommitted transfer changes the stored slot immediately.

The next safe conversion step is differential reading: save two TR-6S blobs,
change exactly one panel parameter, read again, and compare offsets. Repeat for
name, tempo, kit reference, one step on each track, tune, decay, pan, sends,
and tone selection. Only after those offsets agree should a TR-6S blob writer
be added.

The pattern's first 20 bytes appear to retain the TR-8S header layout: name at
`0..15`, little-endian tempo in tenths of a BPM at `16..17`, one-based kit at
`18`, and scale at `19`. This is useful evidence for a read parser, but one
sample is not enough to authorize blob writes or deeper offsets.

### First differential kit capture

On firmware 1.51 / revision 0BDE, kit slot 1 was read with Reverb Time one
panel increment above its original value and again after restoring it. The
1,312-byte blobs differed at exactly one offset: byte `69` was `09` with the
increment and `08` after restoration. This verifies the raw stored Reverb Time
byte for that capture; the mapping to the displayed time still needs testing.
Selecting kit slot 1 also changed three bytes in the previously captured kit
slot 0, at offsets `392`, `444`, and `600`. All are instrument-record level
offsets (`388 + track*52 + 4`), consistent with the documented fader refresh
behavior. Keep kit selection separate from parameter changes in future diffs.

A second differential capture changed Reverb Level by one panel increment on
the same kit slot. The 1,312-byte blobs differed only at offset `70`, changing
from `00` to `01`. After reversing the panel change, the entire blob matched
the previous baseline byte for byte. This verifies the raw stored Reverb Level
offset for that capture; its display-value mapping is still untested.

With the same kit selected, increasing BD Tune one panel increment changed only
offset `390` from `7C` to `7D`. This matches the TR-8S kit record base `388`
plus its tune-field offset `2`. The rest of the instrument records and the
TR-6S display/signed-value mapping still need independent checks.
After reversing the panel change, a fresh kit read matched the complete
1,312-byte baseline byte for byte.

Increasing SD Tune by one panel increment on the same kit changed only offset
`442` from `80` to `81`. This is exactly 52 bytes after BD Tune at `390`,
supporting the TR-8S record stride for the first two TR-6S tracks. It does not
verify the offsets or order of the remaining tracks.
After reversing the panel change, the entire 1,312-byte kit blob again matched
the baseline byte for byte.

Increasing HC Tune one panel increment changed only offset `546` from `80` to
`81`; restoring it made the full blob match baseline again. Offset `546` is
`388 + 3*52 + 2`, the fourth consecutive instrument record in TR-6S order
BD, SD, LT, HC. The TR-8S HC record would be at offset `702` (`388 + 6*52 +
2`). This establishes compact instrument order at least through HC; CH and OH
still need direct checks.

Increasing OH Tune one panel increment changed only offset `650` from `80` to
`81`. This is `388 + 5*52 + 2`, the sixth consecutive record in compact
TR-6S order, rather than the TR-8S OH offset `806`. Together with HC at `546`,
this strongly supports compact six-track kit records. LT and CH remain
unmeasured individually.
After reversing OH Tune, the complete 1,312-byte kit read matched baseline.

Increasing LT Tune one panel increment changed only offset `494` from `80` to
`81`, matching `388 + 2*52 + 2`, the third compact record. After reversing the
change, the whole kit blob matched baseline. Of the six tune positions, only
CH remains unmeasured.

Increasing CH Tune one panel increment changed only offset `598` from `7B` to
`7C`, matching `388 + 4*52 + 2`, the fifth compact record. After reversing the
change, the complete kit blob matched baseline. The tune byte positions for
all six TR-6S tracks have now been checked directly in compact order: BD `390`,
SD `442`, LT `494`, HC `546`, CH `598`, and OH `650`.

The TR-6S Studio fork now exposes a read-only `inspect-kit` command. It labels
name, raw reverb values, and six raw tune values as verified, while showing
tone ID, decay, level, pan, reverb send, delay send, and LFO at the corresponding
TR-8S bulk offsets as candidates. Those other field meanings still need
targeted TR-6S checks before use in an editor or writer.

BD Decay was checked next on kit slot 1. One panel increment changed exactly
offset `391` from `00` to `01`, matching the TR-8S candidate `388 + 0*52 + 3`.
After reversing it, the complete kit blob matched baseline. This confirms the
raw BD Decay storage byte, but not the display-value mapping or other tracks'
decay bytes.

BD Pan was checked by moving one increment right from centre on kit slot 1.
Only offset `394` changed, from `80` to `81`, matching the TR-8S candidate
`388 + 0*52 + 6`. Moving back left restored the complete kit blob. This
confirms the raw BD Pan offset and the tested centre-to-right direction; other
tracks and the full display mapping remain candidates.

Increasing BD Reverb Send one panel increment on kit slot 1 changed only offset
`395` from `00` to `01`, matching the TR-8S candidate `388 + 0*52 + 7`. This
confirms the raw BD send field; other tracks remain candidates.
Reversing the panel change restored the complete kit blob to its baseline.

Increasing BD Delay Send one panel increment on kit slot 1 changed only offset
`396` from `00` to `01`, matching the TR-8S candidate `388 + 0*52 + 8`. This
confirms the raw BD delay-send field; other tracks remain candidates.
Reversing the panel change restored the complete kit blob to baseline.

## Hardware display command

The captured Roland client names `50 00 00 12` as `display`. It sends exactly
32 character bytes. Roland uses it while the system is locked to display text
such as:

```text
Updating...                1/2
```

The surrounding sequence is:

1. Check `playing` at `50 00 00 10`.
2. Lock the panel by sending `01` to `50 00 00 11`.
3. Send 32 ASCII bytes to `50 00 00 12`.
4. Perform the protected operation.
5. Unlock by sending `00` to `50 00 00 11`.

This is arbitrary display text, not a command that navigates to a native
parameter-edit screen. It nevertheless provides the desired feedback by
showing an E16 parameter name and value. The locked sequence below was
visually confirmed on the TR-6S. Run the command from the sibling `oxi` checkout.

```sh
./tools/tr6s_bulk.py display "Reverb Time 127" --hold 3
```

The command refuses while the sequencer is playing unless `--force` is given,
and it unlocks the panel in a `finally` block. Do not put this lock/send/unlock
sequence into every encoder tick until its timing and UI side effects have been
tested. The TR-6S also returns success (`00`) when the display command is sent
without first locking, but a direct visual comparison showed no text on the
screen. The same command became visible when wrapped in the lock/send/unlock
sequence, so the success reply alone does not mean that the display was
updated. Treat the panel lock as required for visible text; direct rate-limited
display writes are not currently a viable E16 implementation.

A timed lock/display/unlock test showed that the display command also needs a
settling delay after the lock. A 50 ms delay blanked the screen but showed no
text. A 500 ms delay followed by a two-second hold showed `FILTER CUTOFF`
clearly, with only a short blank interval before the text. These timings are a
usable starting point for gesture-based E16 feedback, but parameter writes
during the locked interval still need to be verified.

### Next hardware test: parameter writes while locked

Use one reversible parameter with the sequencer stopped:

1. Record its current value so it can be restored.
2. Send panel lock `01`.
3. Wait 500 ms, then display the 32-byte padded parameter name.
4. While the name is visible, send several normal parameter DT1 updates.
5. Hold the label for two seconds, then send panel unlock `00`.
6. Confirm that the parameter changed, the label was readable, and the panel
   returned to normal operation.
7. Restore the original parameter value.

The test implementation must queue or otherwise guarantee the final unlock;
it should also attempt an unlock after any error or interruption. If parameter
writes are accepted while locked, the E16 implementation should display once
per editing gesture rather than once per encoder tick: lock on the first
movement, show the name after 500 ms, and unlock after the gesture becomes
idle. Do not deploy that behavior until the locked parameter-write test passes.

## Other upstream addresses: candidates, not yet TR-6S facts

| Function | TR-8S address/offset | TR-6S status |
|---|---|---|
| Device UID | `50 00 00 14` | Not needed; avoid logging identifiers |
| Get tone | `50 00 00 61` | Candidate; TR-6S size not measured |
| Send system/pattern/kit/tone | offsets `30/40/50/60` | Do not use before parsers and backups exist |
| Commit system/pattern/kit/tone | offsets `00/01/02/03` | Do not use before write testing is authorized |
| PCM tone/sample transfer | offsets `70`–`73` | Candidate; sample layout not verified |

The live addresses `01 00 00 00` (kit), `01 00 00 01` (current pattern),
`01 00 00 02` (next pattern), and `01 00 00 1B` (pattern-select bitmap) already
agree with this repository's independent map. TR-8S Studio adds the important
detail that selecting a pattern requires all three pattern writes, not only
`currentPattern`.
