# TR-6S Studio (port in progress)

This is a work-in-progress adaptation of [ideaCompany/tr8s-studio](https://github.com/ideaCompany/tr8s-studio) for the Roland TR-6S. The code snapshot comes from upstream commit `a62ae22c5f7816a75db61722fc006c536d4f096b` and retains its MIT license.

The goal is a fully featured Studio for the TR-6S's six instrument tracks (BD, SD, LT, HC, CH, OH), with kit and pattern editing, live controls, and Codex as the Studio assistant. See [the roadmap](next-plan.md#project-goal) for the current milestone.

Find Roland's manual, parameter guide, and MIDI chart in the [shared TR-6S reference](../tda/docs/reference/roland-tr6s/README.md) in the sibling `tda` checkout.

The first verified layer is read-only SysEx transport. The model ID is `00 00 00 6D`, and bulk reads return system 752 bytes, pattern 24,504 bytes, and kit 1,312 bytes on firmware 1.51 / revision 0BDE. The earlier larger sizes in the [TR-6S port notes](docs/TR8S_STUDIO_PORT.md) came from an ALSA sequencer text-parser error; that parser has been corrected.

## Read a raw blob

Install this package in a Python environment, then run:

```sh
tr6s info
tr6s read-blob pattern 0 /tmp/tr6s-pattern-000.bin
tr6s read-blob kit 0 /tmp/tr6s-kit-000.bin
tr6s read-blob system 0 /tmp/tr6s-system.bin
tr6s inspect-kit 1
tr6s inspect-kit 1 --file /tmp/tr6s-kit-001.bin
tr6s diff-kit /tmp/kit-before.bin /tmp/kit-after.bin
tr6s inspect-pattern 0
tr6s inspect-pattern 0 --file /tmp/tr6s-pattern-000.bin
tr6s diff-pattern /tmp/pattern-before.bin /tmp/pattern-after.bin
```

The device must be stopped for a bulk read. The CLI uses the TR-6S MIDI 1 ALSA sequencer port so it can coexist with the Pi's MIDI router and connected E16. Set `TR6S_SEQ_PORT` to a `client:port` value if automatic discovery does not find it. The output path must not already exist.

`inspect-kit` groups the hardware-confirmed name, kit-common header fields (reverb, delay, MFX, sidechain, kit LFO, kit level, and the six track colours), six raw tune values, and the compact-record fields verified on every track (decay, level, gain, pan, both sends, LFO dest/depth, and the SysEx-mapped instrument / Inst FX parameter bytes) under `verified`. Tone ID remains under `candidates`. Those candidate labels come from TR-8S bulk offsets applied to the confirmed compact TR-6S records and have not been checked by a TR-6S tone-select capture. The command reads only and does not expose an editor.

`diff-kit` reports changed offsets between two saved kit blobs and labels a field as `verified_field` or `candidate_field`. A candidate label is a pointer for the next panel check, not a confirmed TR-6S field.

`inspect-pattern` reads a 24,504-byte pattern. Panel tests on pattern 1-01 found a step velocity byte for each of the six tracks in variation A. BD step 5 is at byte 164, SD step 3 at 220, LT step 3 at 284, HC step 3 at 348, CH step 16 at 464, and OH step 3 at 476. These offsets fit the compact track order `BD SD LT HC CH OH`, with 64 bytes per track and four bytes per step. OH step 4 in A is at byte 480. OH step 3 in B and H is at bytes 2912 and 17528, consistent with a 2,436-byte variation stride. The inspector reports the captured raw bytes under `verified`. The full step, variation, and motion layouts remain provisional. `candidates.header` shows the name at the inherited TR-8S offset. Step labels use zero-based indices.

`verified.tempo` reports pattern tempo at bytes 16–17 as a little-endian integer in tenths of a BPM. A panel edit from 140.0 to 140.1 BPM changed `78 05` to `79 05`. Returning to 140.0 restored the entire blob.

`verified.kit` reports the kit reference at byte 18. The raw byte matches the one-based panel number. Changing kit 001 to 002 changed `01` to `02`.

`verified.shuffle` reports byte 32 and its decoded value, the raw byte minus `0x80`. A panel edit from 0 to +1 changed `80` to `81`. Returning to 0 restored the entire blob.

`verified.scale` reports byte 19. The verified values are `00` for 8th (T), `01` for 16th (T), `02` for 16th, and `03` for 32nd.

The inspector also reports the raw variation selection at byte 48. Isolated panel tests produced `01` for A only, `02` for B only, `03` for A and B together, and `80` for H only. The bits for C–G remain unverified.

On A's BD step 1, byte 916 holds the Tune motion value (`80` at 0, `81` at +1). Byte 919 carries the Tune presence bit `0x80`. Clearing Tune on that step restored both bytes to zero and matched the baseline.

On A's OH step 1, adding Tune at 0 set bytes 1236 and 1239 to `80`. These offsets fit the sixth motion lane, five 64-byte lanes after BD.

On A's BD step 1, entering Decay at 120 set byte 917 to `78` and set the `0x40` presence bit in byte 919. Clearing Decay restored the full pattern.

`diff-pattern` compares two saved pattern blobs and emits changed ranges in offset order. Consecutive bytes that share a label form one range. Each range looks like:

```json
{"offset": 148, "length": 1, "before": [0], "after": [112], "before_hex": "00", "after_hex": "70", "verified_field": null, "candidate_field": "A_BD_step00_velocity"}
```

`before` and `after` are the raw bytes. `verified_field` is null until a capture promotes an offset. `candidate_field` is null when the layout has no name for that byte. A candidate label is a hypothesis for the next panel check, not a confirmed TR-6S field. The commands read only.

BD Decay is now confirmed at offset 391: one panel increment changed only `00` to `01`, and reversing it restored the full 1,312-byte baseline. The inspector marks this raw field as verified.

BD Pan is confirmed at offset 394: one increment right from centre changed only `80` to `81`, and moving left restored the entire kit blob. The inspector marks its raw byte as verified.

BD Reverb Send is confirmed at offset 395: one panel increment changed only `00` to `01`, and reversing it restored the full kit blob. The inspector marks this raw byte as verified.

BD Delay Send is confirmed at offset 396: one panel increment changed only `00` to `01`, and reversing it restored the full kit blob. The inspector marks this raw byte as verified.

OH Pan is confirmed at offset 654: E16 channel 12 CC 70 value 82 changed only that byte from `A6` (166) to `A4` (164), and value 83 restored the entire kit blob. The inspector marks this raw byte as verified.

OH Delay Send is confirmed at offset 656: E16 channel 12 CC 74 value 111 changed only that byte from `E0` (224) to `DE` (222), and value 112 restored the entire kit blob. The inspector marks this raw byte as verified.

A 2026-11-18 E16 CC session on kit slot 1 verified the remaining pan, reverb-send, and delay-send offsets for SD, LT, HC, CH, and OH Reverb Send. Each change touched one predicted byte at compact-record base+offset. Most fields restored with the original CC. A few stored bytes sit off the 7-bit CC grid (SD Reverb Send 65, LT Pan 127, HC Delay Send 189) and were restored with a live-parameter SysEx DT1 of the exact byte. See `next-plan.md` for CC numbers, channels, and scaling.

A later 2026-11-18 session, with the TR-6S already on kit 0 and no kit/pattern select sent, verified native TR-6S CCs for tune, decay, and level on every track of kit slot 0. Those CCs are received on Pattern Ch 10 and affect only the currently selected kit; E16 Lua SysEx writes address a specific kit slot instead. Layout is the same `388 + 52*track` record used on kit 1, with tune at base+2, decay at base+3, and level at base+4. Native scaling is `CC * 2` for tune, and `CC * 2` (CC 127 → 255) for decay and level. CH Tune was off-grid (141) and was restored with SysEx. Level CCs persisted through bulk reads in this session; selecting a kit can still refresh level bytes from the physical faders.

A same-day live SysEx session on kit slot 0 (no kit or pattern select; every probe restored; final kit 0 matched the session baseline) paired documented DT1 addresses `10 00 <page> <param>` with blob offsets. Instrument gain is record +5 (SysEx `1@ 0A`), not +37; +37 is FM note (`1@ 47`). LFO dest/depth are +10/+11. Inst FX records start at byte 960 with a 32-byte stride (not 1024); parameter 1 is at record+5 (`2@ 09`). Kit-common reverb, delay, MFX, sidechain, kit LFO, kit level, and BD..OH colours landed in the header. Encodings, the address map, and the two unverified probes are in `next-plan.md`. That session could not read the current pattern without a select, so pattern header writes were skipped. A later [two-port ALSA capture](notes/pi-rq1-endpoint-20261204.jsonl) read the current pattern without a select.

## Use TR-6S Studio

Stop playback and start Studio on the machine connected to the TR-6S.

```sh
env PYTHONPATH=src python3 -m tr6s.server
```

Open `http://127.0.0.1:8733`. Studio reads the current pattern number through USB MIDI 2, then loads that pattern and its assigned kit. If the current-number read fails, enter a pattern slot such as `1-01` and click **Load pattern**. These reads do not select either slot on the TR-6S. Switch between variations A–H to preview step velocities for all six tracks.

While stopped, click an outlined step to toggle it between rest and velocity `80`. Studio checks the old velocity, backs up the slot, and verifies the full pattern after the edit. **Undo last step edit** restores the original velocity. Outlined steps are the positions confirmed by panel captures. The transfer changes the addressed pattern slot immediately and does not issue the hardware **WRITE** command.

Select an instrument strip to edit Tune, Decay, Level, Gain, Pan, Reverb Send, or Delay Send for that track. Gain and Pan use raw values. **Undo last kit edit** restores the last verified change in the current tab if the device value still matches the edit. Selecting a kit on the hardware can refresh its track levels from the physical faders.

### Follow playback and pattern changes

With **Tx EditData** enabled on the TR-6S, Studio follows playback, step position, and pattern changes from USB MIDI 2. Studio loads the initial pattern automatically while stopped. If the TR-6S announces a new pattern during playback, Studio waits until Stop to read it and its assigned kit. Reads and edits require stopped playback.

Studio listens for MIDI clock and transport on Tonverk MIDI 1 when available and on TR-6S MIDI 1 otherwise. To use a different source, pass `--clock-port CLIENT:PORT` using the address from `aseqdump -l`. The TR-6S step position takes priority over the clock-derived playhead.

### Ask Codex in Studio

Install the Codex CLI on the machine running Studio and sign in there. Open Studio through `http://127.0.0.1:8733` or `http://localhost:8733`. Load a pattern, then ask Codex to “turn BD Tune up one on this kit.” Codex receives the pattern, viewed variation, assigned kit, and selected track. Verified edits appear in the kit controls and can be undone there. To try the workflow with an in-memory kit, start Studio with `--offline`.

To connect a separate Codex session, run `env PYTHONPATH=src python3 -m tr6s.mcp_server` from this checkout as a stdio MCP server. It exposes `kit_read_parameters`, `kit_edit_parameter`, `pattern_read_preview`, and `pattern_edit_step`.

Studio uses the ALSA sequencer. Start it with `--offline` to try the same screen and edit an in-memory kit without a connected TR-6S. `--kit-editor` remains an alias for the default interface. `--legacy` opens the original upstream hardware path.

Stop playback, then use `edit-kit` with a zero-based kit slot, a track, and an exact raw value. Gain accepts 0 to 170. The other controls accept 0 to 255. Slot 0 is kit 001 on the panel. Use `inspect-kit` to see the raw values before choosing an edit.

```sh
tr6s inspect-kit 0
tr6s edit-kit 0 BD tune 125 --expect 124
tr6s edit-kit 0 BD tune 124 --expect 125
```

Each edit sends a single parameter message and checks the entire kit on readback. The result includes the original raw value so you can undo the edit exactly. `--expect` checks the current value before sending the edit. Run one Studio MIDI operation at a time. The command does not send the hardware WRITE command.

## Current limits

Step editing requires stopped playback. General bulk uploads, commits, sample uploads, and tone deletion are disabled in the transport.

See [the pattern capture plan](next-plan.md#resume-at-the-tr-6s) for the remaining mapping work. Kit tone selection remains a candidate. Native TR-6S CCs for tune, decay, and level edit the current kit on channel 10.

Differential captures on kit slot 1 have confirmed raw Reverb Time at offset 69 (`08` to `09` for one increment) and raw Reverb Level at offset 70 (`00` to `01`). Each change affected exactly one byte, and the full blob matched its baseline after restoration. Both fields are exposed for reading; their display-value mappings remain to be verified.

A BD Tune increment on the same kit changed only byte 390 (`7C` to `7D`), and the full blob matched baseline after the knob was restored. This agrees with the TR-8S record base `388` plus its tune field offset `2`, but it does not establish the remaining instrument records or signed value mapping. The raw byte is available as `Kit.bd_tune_raw`.

An SD Tune increment changed only byte 442 (`80` to `81`), and the full blob matched baseline after restoration. The 52-byte gap from BD Tune matches the first two TR-8S instrument records. The raw byte is available as `Kit.sd_tune_raw`.

HC Tune changed only byte 546 (`80` to `81`), and the blob matched baseline after restoration. This is the fourth consecutive 52-byte record (`388 + 3 × 52 + 2`). The TR-8S HC position would be byte 702, so the TR-6S uses compact track order at least through HC. The raw byte is available as `Kit.hc_tune_raw`.

OH Tune changed only byte 650 (`80` to `81`), then the full blob matched baseline after restoration. It is the sixth consecutive 52-byte record (`388 + 5 × 52 + 2`). Together with the HC capture, this supports compact six-track kit order. The raw byte is available as `Kit.oh_tune_raw`.

LT Tune changed only byte 494 (`80` to `81`) and returned to a full baseline match after restoration. This verifies the third compact record. The raw byte is available as `Kit.lt_tune_raw`.

CH Tune changed only byte 598 (`7B` to `7C`) and returned to a full baseline match after restoration. This confirms the fifth compact record and completes a direct tune-offset check for all six TR-6S tracks. `Kit.tune_raw(track)` reads these raw bytes; the signed/display mapping remains unverified. Decay, level, gain, pan, both sends, LFO dest/depth, and the SysEx-mapped instrument / Inst FX parameter bytes are now verified on every track; tone selection is still a candidate.

## Source

This is a GitHub fork of `ideaCompany/tr8s-studio` at upstream commit `a62ae22c5f7816a75db61722fc006c536d4f096b`. The original binary assets and test fixtures are retained in the fork.
