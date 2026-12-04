# TR-6S Studio handoff

## Project goal

Build a fully featured TR-6S Studio by porting [`ideaCompany/tr8s-studio`](https://github.com/ideaCompany/tr8s-studio) from upstream commit `a62ae22`. Adapt the kit editor, pattern editor, live Studio interface, and assistant workflows to the TR-6S's six instrument tracks (BD, SD, LT, HC, CH, OH). Include the TR-6S kit-wide controls, variations, fills, and motion as their operations are verified. Use Codex as the Studio assistant. The target workflow is to ask Codex about the connected device in natural language, apply a supported edit through Studio tools, and see the verified result in Studio.

Build the editors around verified device operations. For each field, record the confirmed raw read, the decoded panel values, and any verified write and restore. The slot-addressed Tune and Decay operation is the first verified Studio write. Bulk uploads and hardware commits require their own verification.

## Pattern panel capture handoff (2026-12-04 evening)

Studio is a separate editor project, not part of live-performance preparation.

Five isolated panel changes on stopped pattern `1-01` verified these zero-based offsets in the 24,504-byte pattern blob:

| Parameter | Offset | Observed panel and raw values |
| --- | ---: | --- |
| Auto Fill Sw | 107 | OFF = 0, ON = 1 |
| Auto Fill Cycle | 108 | 16 = 1, 8 = 3 |
| Auto Fill Select | 109 | A = 0, SCATTER = 10 |
| Motion Sw | 112 | OFF = 0, ON = 1 |
| KIT Sw | 114 | OFF = 0, ON = 1 |

Each changed capture differs from its baseline at exactly the listed byte. These observations verify reads, not live SysEx write addresses or software edits. Cycle and Select values outside this table remain unverified. No application code changed in this session.

The owner confirmed the final settings as KIT Sw ON, Auto Fill Sw OFF, Cycle 16, Select SCATTER, and Motion ON. Pattern `1-01` remained stopped. No hardware WRITE was requested. The final Motion restore is confirmed by the owner, without a restore dump. KIT Sw and Auto Fill Select have exact full-pattern restore reads. Later captures also confirm restoration of Auto Fill Sw and Cycle.

Read the [capture reference](notes/pattern-panel-captures-20261204.md) for evidence files, panel operations, and the Motion capture discrepancy. Binary captures are local and gitignored; the JSON records preserve paths, values, and hashes for commit.

### Resume tomorrow

1. Confirm the selected pattern and stopped transport after any restart. Take a fresh baseline rather than assuming tonight's unsaved settings survived.
2. Resume with fill length. Open **SHIFT + STEP LOOP (LAST)** and use VALUE to select **FILL IN 1**, after H. Ask the owner for its current last step before changing it. The manual documents this route, but it has not been exercised in this session. Capture one last-step change, then let the owner restore it. Repeat separately for FILL IN 2.
3. Complete Cycle and Select value coverage if Studio needs the full enumerations. Only the values above have panel evidence.
4. Promote the captured read fields into `src/tr6s/pattern.py`, with offline behavior checks. Keep software editing disabled until a separate write-and-restore test verifies the operation.

For routine restores, accept the owner's panel confirmation and proceed directly to the next check. Request a restore dump only when a diff is unexpected or the panel value is uncertain. Give one concrete panel instruction at a time. Auto Fill is under **SHIFT + FILL IN TRIG**, not PTN SETTING. **SHIFT + VARIATION** opens Motion; use VALUE to change ON or OFF instead of assuming the shortcut toggles it.

## TR Editor evidence handoff (2026-12-04)

The sibling `../tr6s-editor` checkout on branch `script` contains the installed `Script/Script.xml` and three text tables. `scripts/build_editor_parameter_declarations.py` extracts all 124 structure types, 1,891 value declarations, and the `ScaleSelect` number table into `notes/editor-parameter-declarations.json`. `scripts/build_editor_tone_lookup.py` reads `ToneDetailsConfigTable.dat`, checks all 24 panel observations and 429 earlier candidates, and writes 499 names to `notes/factory-tones/editor-tone-lookup.json`. Fifteen additional editor entries are absent from Roland's TR-6S preset list and are excluded. Regenerate both files from the sibling checkout; run each builder with `--check` before committing a change.

`kit.get` includes names under `tone_candidates` for IDs inferred from the kit record. The name table is editor evidence. It does not verify the tone ID in a live kit or supply acoustic measurements. The six proposed 808 panel captures below remain optional independent checks; the editor table already supplies their expected IDs.

The installed editor's XML declares model `00 00 00 45`, while Windows helper RQ1 captures used TR-6S model `00 00 00 6D`. The runtime model selection inside the editor remains unresolved. The Windows captures confirmed current kit and pattern reads, two names, and three numeric kit fields. On 2026-12-04, earlier Pi raw and sequencer reads timed out because they listened on MIDI 1. A single ALSA reader subscribed to MIDI 1 and MIDI 2 received matching current pattern and kit DT1 replies on MIDI 2 after RQ1 requests to MIDI 1. Both returned raw slot 0. The same Pi reported firmware 1.51, revision 0BDE, stopped. Studio now reads the initial pattern with a dedicated ALSA MIDI 2 receiver. The separate raw `Transport.read_current_slot` diagnostic still listens on MIDI 1. Chromium automatically loaded the panel-selected `1-02 MUGS GAME` and kit `002 MUGS___Kit`, with six tracks and no browser errors. A simulated failed startup read restored manual loading. [Pi capture](notes/pi-rq1-endpoint-20261204.jsonl)

Next checks, in order:

1. **Pi read endpoint confirmed.** Send the model `6D` RQ1 to ALSA MIDI 1 and receive the DT1 reply from MIDI 2. [The bounded capture](notes/pi-rq1-endpoint-20261204.jsonl) records both directions for pattern and kit. [The probe](scripts/probe_alsa_current_slot.py) repeats the check with one reader. Studio startup now uses a bounded MIDI 2 read and falls back to manual loading on failure. The live Chromium check loaded panel-selected `1-02 MUGS GAME` without a click on Load.
2. The evening panel captures above verified blob offsets for `KIT REFFERENCE SW`, Auto Fill Sw, Cycle, Select, and `MOTION SW`. Fill lengths and live write addresses remain unresolved. Use the XML structure ancestry and recovered parser as candidate evidence, then verify each operation on the TR-6S. Accept owner confirmation for routine restores; take a restore dump for uncertainty or an unexpected diff.
3. Compare editor tone IDs against a fresh stopped kit read when a panel operator is available. Preserve the observed, editor-derived, and unverified labels separately. Do not infer TR-6S support for the fifteen editor-only entries.

## Studio port commit plan (2026-12-01)

Port the inherited Studio in `src/tr6s/web/index.html`, `app.js`, and `app.css`. Use the six-track sequencer tools already in the working tree for reads and verified kit edits. The target is one view where the performer can see the pattern and kit, make changes through the grid or selected track, and ask Codex to apply an edit that appears in the same view. The upstream reference checkout is `../tr8s-studio` at `a62ae22`. Broader panel mapping can wait.

1. **Put the pattern and kit in the inherited Studio.** Done. The default Studio combines the inherited grid, A–H tabs, and instrument strips with the seven verified kit controls and undo. Loading a pattern reads its assigned kit without selecting either on the hardware. The offline mode uses in-memory TR-6S blobs. Chromium loaded hardware pattern `1-01` and its kit through read-only calls. In offline mode, Chromium showed six tracks and 16 steps, switched from A to H, and edited and restored BD Tune.
2. **Connect Codex to the Studio chat panel.** Done. The panel sends the pattern slot, viewed variation, assigned kit, selected track, and displayed kit values to the signed-in Codex CLI. It uses the same verified tools as MCP, checks the pattern’s kit assignment and the expected value, and shows confirmed edits in the strip. Chromium with signed-in Codex changed BD Tune from −4 to −3 on the offline kit and restored −4 with Undo. A stale view required refresh, and a simulated running transport refused the edit. HTTP tests confirmed single-byte write and full-kit restore.
3. **Follow the TR-6S during playback.** Studio listens for one clock source and reads TR-6S MIDI 2 reports for pattern, playback, and step position. Studio reads the initial slot through MIDI 2 at page startup. Studio queues new pattern reports during playback and reads the latest slot after Stop. Chromium followed real USB Start and Stop on `GCSES` and showed the moving playhead. The Pi bridge journal confirmed real pattern announcements. The browser pattern-change check used an isolated ALSA replay because the panel was unattended.
4. **Enable direct step editing. Done.** On a stopped TR-6S, Studio can edit one captured velocity position from the grid or Codex and undo it. Writes back up the pattern, check the expected old value, and verify the full readback. The hardware transfer round trip and browser grid edit/undo both passed on the designated pattern below. Signed-in Codex edit/undo passed in offline mode. Step editing remains disabled during playback. Hardware WRITE, fills, motion, and tone swaps remain separate work.

The owner designated pattern `5-15` (`626_Variation_1`, slot 78) for the stopped transfer test. On firmware 1.51 revision 0BDE, writing variation A BD step 5 changed only byte 164 from `00` to `50`. Transferring the original restored all 24,504 bytes. The preflight and restored SHA-256 both read `89515b74a2a8152bffece25a00dcf1d82ca4d4adfcad6a1160a1043384b0f5bb`. The diagnostic used the pattern slot transfer and skipped hardware WRITE. [Before](backups/tr6s-stage4-5-15-20261201-dWtawu/round-trip/before.bin) · [Edited](backups/tr6s-stage4-5-15-20261201-dWtawu/round-trip/after.bin) · [Restored](backups/tr6s-stage4-5-15-20261201-dWtawu/round-trip/restored.bin)

Run the offline suite and the stage’s behavior check before each commit. The first three stages can proceed while the disposable pattern slot is being arranged. See [Use TR-6S Studio](README.md#use-tr-6s-studio) for the current interface and the offline launch command.

## Factory tone names and kit 031 handoff (2026-12-02)

The [earlier factory tone evidence](notes/factory-tones/README.md) contains 429 candidate ID/name pairs. The installed editor table now supplies all 499 names in `notes/factory-tones/editor-tone-lookup.json`, and every earlier candidate agrees. `kit.get` uses the editor lookup for tone candidates. User samples are excluded. Run `python3 scripts/build_editor_tone_lookup.py --check` to verify the saved lookup against the editor table and panel observations.

Kit 031 is currently assigned BD `808 Bass2` (1), SD `606 Gate Cymbal` (80), LT `FM Kick Model` (152), HC `626 Kick1` (181), CH `OSC Sine Low` (451), and OH `Syn.Str 7th` (521). The owner confirmed the batch and the kit bulk read captured those IDs. Hardware WRITE was not requested. The original tones have not been restored. [Before](backups/tr6s-instrument-names-20261202/kit-031-before-boundary-check.bin) and [after](backups/tr6s-instrument-names-20261202/kit-031-boundary-check.bin) captures are available locally.

### Optional panel check: confirm the 808 ACB ordering

Resume with the owner at the panel on December 3. Hermes card `t_64cc6c61`, "Capture six TR-6S 808 ACB tone IDs at the panel", is Ready and unassigned on the `tda` board.

Confirm scratch kit 031 and stopped playback. Take a fresh baseline before the owner changes the tones. Power cycling or kit selection may have changed the state recorded above. Then ask the owner to assign this batch without using hardware WRITE.

| Track | Category | Tone |
| --- | --- | --- |
| BD | TOM | 808 Low Tom |
| SD | TOM | 808 Noise Tom L |
| LT | PERC1 | 808 Low Conga |
| HC | PERC1 | 808 Full Conga |
| CH | RS | 808 Rim Shot |
| OH | PERC2 | 808 Claves |

After the owner confirms all six names, capture kit slot 30 with `env PYTHONPATH=src python3 -m tr6s.cli read-blob kit 30 <new-output-file>`. Record the six IDs and capture provenance in `notes/factory-tones/panel-observations.json`. Use the results to test how the 808 block orders tom, noise-tom, conga, and percussion variants. These assignments have not yet been captured.

If the optional panel check runs, add its observations and confirm they agree with the editor lookup. The editor table includes IDs 158 through 172 that are absent from Roland's TR-6S preset list. Do not assume those editor entries are selectable on the TR-6S without a panel observation.

## Earlier kit 031 capture handoff (2026-12-01)

Use scratch kit 031 (`FM House`, CLI slot 30). Keep playback stopped and leave WRITE untouched. The December 1 baseline confirmed that SD Saturator Post2Type, Post3Type, Sense, and PostGain had returned to HSV, PKG, −48 dB, and 0 dB. [December 1 baseline](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-resume-2026-12-01T08-18-06-288Z.bin)

The owner confirmed restoring SD Saturator PreGain to 0 dB and PreType to THRU on the panel.

Use panel confirmation after routine restores. For a batch, record the exact before and after values and use distinct click counts where possible. Isolate a control in a separate capture if the batch diff is ambiguous.

After kit 031 was selected on December 1, the baseline read raw 0 for Kit Delay Level, 96 for BD Tune, 0 for BD Morph, and 62 for LT Tune. LT and CH Level read 198 and 243. Use this baseline for the current batch.

## Kit 031 panel captures (2026-11-30)

All offsets are zero-based positions in the 1,312-byte kit dump. The session ran on firmware 1.51, revision 0BDE. The panel supplied before and after values, and read-only dumps supplied the raw values. Capture links point to local files ignored by Git. For panel labels and ranges, see the [shared Roland TR-6S reference](../tda/docs/reference/roland-tr6s/README.md).

### LT sample controls and BD Morph

| Control | Offset | Panel values | Raw values | Capture |
| --- | ---: | --- | --- | --- |
| LT Coarse Tune | 520 | 0 → +1 | 24 → 25 | [Sample batch](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lt-sample-batch.bin) |
| LT Rate | 521 | +1.00 → +0.99 | 200 → 199 | Same batch |
| LT Spread | 522 | +8 → +9 | 58 → 59 | Same batch |
| LT Bit Reduce | 523 | 0 → 2 | 0 → 2 | Same batch |
| LT sample Attack | 524 | 0 → 3 | 0 → 3 | Same batch |
| LT Hold Mode | 525 | Whole, Time, Step | 0, 1, 2 | [Step](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lt-hold-mode-step.bin), [Whole](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lt-hold-mode-whole.bin) |
| LT Hold Time | 526 | 0 → 1 | 0 → 1 | [Time](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lt-hold-time-one.bin) |
| LT Hold Step | 527 | 1.0 → 1.5 | 1 → 2 | [Step count](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lt-hold-step-one-point-five.bin) |
| LT Flt Type | 528 | LPF → HPF | 0 → 1 | [Sample batch](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lt-sample-batch.bin) |
| BD Morph on FM Taste | 416 | −128, −127, 0 | 0, 1, 128 | [−127](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-bd-fm-morph-minus-127.bin), [0](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-bd-fm-morph-zero.bin) |

All six LT sample batch controls returned to their original bytes. Two other changes persisted through the restore. Kit Delay Level at byte 110 went from 0 to 2, and LT Tune at byte 494 went from 62 to 25. The cause is unknown. [Sample restore](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lt-sample-batch-restored.bin)

BD Morph fits `raw = displayed Morph + 128` at the three measured values. BD Morph was still at 0 during the Hold Mode Whole capture. The later LFO Depth capture confirmed its return to −128 and LT Hold Mode's return to Time. [Restore within the LFO capture](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-bd-lfo-depth-plus-one.bin)

### Instrument and kit LFO

| Control | Offset | Panel values | Raw values | Capture |
| --- | ---: | --- | --- | --- |
| BD LFO Depth | 399 | −1, 0, +1 | 127, 128, 129 | [−1](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-bd-lfo-depth-minus-one.bin), [+1](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-bd-lfo-depth-plus-one.bin) |
| BD LFO destination | 398 | Tune, Decay, Level, Pan | 1, 2, 3, 4 | [Tune baseline](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lt-hold-mode-restored.bin), [Decay](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-bd-lfo-dest-decay.bin), [Level](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-bd-lfo-dest-level.bin), [Pan](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-bd-lfo-dest-pan.bin) |
| BD LFO destination | 398 | ReverbSend, DelaySend, InstFX, Morph | 5, 6, 7, 36 | [ReverbSend](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-bd-lfo-dest-reverb-send.bin), [DelaySend](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-bd-lfo-dest-delay-send.bin), [InstFX](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-bd-lfo-dest-inst-fx.bin), [Morph](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-bd-lfo-dest-morph.bin) |
| LT LFO destination | 502 | Tune → Coarse | 1 → 11 | [Coarse](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lt-lfo-dest-coarse.bin) |
| Kit LFO Waveform | 248 | SIN, TRI, S&H | 0, 1, 4 | [TRI](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lfo-waveform-tri.bin), [S&H](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lfo-waveform-sample-hold.bin) |
| Kit LFO Rate with Tempo Sync on | 249 | 32.00 → 31.75 steps | 128 → 129 | [Synced Rate](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lfo-rate-31p75-step.bin) |
| Kit LFO Rate with Tempo Sync off | 249 | 128 → 129 | 128 → 129 | [Unsynced Rate](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lfo-rate-unsynced-129.bin) |
| Kit LFO Tempo Sync | 250 | ON → OFF | 1 → 0 | [Tempo Sync OFF](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lfo-tempo-sync-off.bin) |

BD LFO Depth fits `raw = displayed depth + 128` around zero. LFO destination codes depend on the option and can skip values. Between the Pan and ReverbSend captures, BD Tune at byte 390 changed from raw 96 to 26, and BD Morph at byte 416 changed from raw 0 to 138. The owner was adjusting the panel and chose to keep both values. BD and LT LFO destinations later returned to Tune. Kit LFO ended at SIN with Tempo Sync on and Rate at 32.00 steps. [Baseline after the panel changes](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lfo-baseline-check.bin)

### Instrument FX

The first FX record byte read 8 at byte 960 with BD set to L BOOST and 13 at byte 992 with SD set to Saturator. Both FX types stayed fixed during the captures. Record offset +5 held Boost for L BOOST and Drive for Saturator. Saturator PreType appeared before Drive on the panel and was stored at +6.

| Track and FX control | Offset | Panel values | Raw values | Capture |
| --- | ---: | --- | --- | --- |
| BD L BOOST Boost | 965 | 128 → 129 | 128 → 129 | [Boost](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-bd-inst-fx-l-boost-129.bin) |
| BD L BOOST Frequency | 966 | 128 → 129 | 128 → 129 | [Frequency](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-bd-inst-fx-l-frequency-129.bin) |
| SD Saturator Drive | 997 | 11 → 12 dB | 11 → 12 | [Drive](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-sd-inst-fx-saturator-drive-12.db.bin) |
| SD Saturator PreType | 998 | THRU → LPF | 0 → 1 | [PreType](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-sd-inst-fx-saturator-pretype-lpf.bin) |
| SD Saturator PreType | 998 | THRU → LSV | 0 → 3 | [December 1 batch](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-sd-inst-fx-saturator-pretype-lsv-pregain-plus-one.bin) |
| SD Saturator PreFreq | 999 | 55.6 → 57.1 Hz | 39 → 40 | [PreFreq](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-sd-inst-fx-saturator-prefreq-57p1.bin) |
| SD Saturator PreGain | 1000 | 0 → +1 dB | 24 → 25 | December 1 batch |
| SD Saturator Post1Type | 1001 | LSV → HSV | 3 → 4 | [Post1Type](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-sd-inst-fx-saturator-post1type-hsv.bin) |
| SD Saturator Post1Freq | 1002 | 201 → 206 Hz | 88 → 89 | [Post1Freq](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-sd-inst-fx-saturator-post1freq-206.bin) |
| SD Saturator Post1Gain | 1003 | −1, 0, +1 dB | 23, 24, 25 | [−1 dB](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-sd-inst-fx-saturator-post1gain-minus-one.bin), [+1 dB](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-sd-inst-fx-saturator-post1gain-plus-one.bin) |
| SD Saturator Post2Type | 1004 | HSV → LPF | 4 → 1 | [Type, Sense, and PostGain batch](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-sd-inst-fx-saturator-type-sense-gain-batch.bin) |
| SD Saturator Post2Freq | 1005 | 96.4 → 99 Hz | 60 → 61 | [Post2Freq](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-sd-inst-fx-saturator-post2freq-99.bin) |
| SD Saturator Post2Gain | 1006 | 0 → +2 dB | 24 → 26 | [Post-filter batch](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-sd-inst-fx-saturator-post-batch.bin) |
| SD Saturator Post3Type | 1007 | PKG → HPF | 4 → 2 | Type, Sense, and PostGain batch |
| SD Saturator Post3Freq | 1008 | 994 → 1020 Hz | 149 → 150 | Post-filter batch |
| SD Saturator Post3Gain | 1009 | −1 → −4 dB | 23 → 20 | Post-filter batch |
| SD Saturator Post3Q | 1010 | 0.5 → 0.9 | 5 → 9 | Post-filter batch |
| SD Saturator Sense | 1011 | −48 → −43 dB | 12 → 7 | Type, Sense, and PostGain batch |
| SD Saturator PostGain | 1012 | 0 → +2 dB | 48 → 50 | Type, Sense, and PostGain batch |

The measured PreGain, Post1Gain, Post2Gain, and Post3Gain values fit `raw = gain in dB + 24`. Sense moved in the opposite direction from the displayed value. The December 1 batch changed only bytes 998 and 1000.

## Resume after the 2026-11-29 session

The TR-6S was left stopped on pattern 1-01 (`GCSES`), variation A, with kit 001 (`TR-909_GCSES`). A ends at step 16. OH has the only enabled track override and ends at step 3. BD is back on `909 Attack Bass`. The pattern and kit both matched their full baselines after the tests. The inspector and diff now label the confirmed Tone ID low byte, Last Step bytes, override mask, and variation A Accent bytes. The offline suite passed with 376 tests and 195 subtests, with 169 skipped. [Hardware captures](#tone-last-step-and-accent-captures-2026-11-29)

On 2026-11-30, the Accent and variation B Last Step tests each restored the full pattern to the B baseline. The TR-6S was left stopped on 1-01 with B selected. [Hardware captures](#accent-and-last-step-captures-2026-11-30)

Continue with fresh stopped baselines and change one panel control at a time. Use panel confirmation for routine restores. Read back the restore if the original value is uncertain or the capture shows unexpected changes.

1. **Kit 001.** Resolve the seven residual BD bytes and the SD Reverb Send difference with the owner. Reloading the saved `GCSES` pattern left the seven BD differences in place.

The capture files are local and Git ignores them. Pattern writes remain disabled.

## BD instrument panel values (2026-11-30)

In kit 001 (`TR-909_GCSES`), the BD Tune display values −4, 0, and +4 read `7C` (124), `80` (128), and `84` (132). Each capture matched the baseline outside byte 390. All three values fit `raw = displayed Tune + 128`. The owner confirmed the panel restore to −4. The same batch baseline holds raw BD Decay `00` at byte 391 for the next display-value capture. [−4 baseline](backups/tr6s-params-20261130-zZs4ys/kit-000-bd-tune-panel-baseline.bin) · [0 capture](backups/tr6s-params-20261130-zZs4ys/kit-000-bd-tune-panel-zero.bin) · [+4 capture](backups/tr6s-params-20261130-zZs4ys/kit-000-bd-tune-panel-plus4.bin)

The BD Decay display values 0, 1, and 128 read `00`, `01`, and `80` at byte 391. Both edited captures matched the baseline outside byte 391 and confirmed that Tune returned to raw 124. The owner confirmed the panel restore to 0. [Decay 1 capture](backups/tr6s-params-20261130-zZs4ys/kit-000-bd-decay-panel-one.bin) · [Decay 128 capture](backups/tr6s-params-20261130-zZs4ys/kit-000-bd-decay-panel-128.bin)

BD Pan at `L2`, `L1`, centre, and `R1` reads `7D`, `7E`, `80`, and `81` at byte 394. The edits changed only that byte. These panel settings leave `7F` unobserved. The owner confirmed the panel restore to centre. [Pan L2 capture](backups/tr6s-params-20261130-zZs4ys/kit-000-bd-pan-l2.bin) · [Pan L1 capture](backups/tr6s-params-20261130-zZs4ys/kit-000-bd-pan-one-left.bin) · [Pan R1 capture](backups/tr6s-params-20261130-zZs4ys/kit-000-bd-pan-r1.bin)

BD Gain at −0.5 dB, +0.0 dB, and +0.5 dB reads `50` (80), `51` (81), and `52` (82) at byte 393. These values fit `dB = (raw - 81) / 2` around zero. Both edited captures matched the baseline outside byte 393 and confirmed Pan was at centre. The owner confirmed the panel restore to +0.0 dB. [Gain −0.5 dB capture](backups/tr6s-params-20261130-zZs4ys/kit-000-bd-gain-minus-half-db.bin) · [Gain +0.5 dB capture](backups/tr6s-params-20261130-zZs4ys/kit-000-bd-gain-plus-half-db.bin)

The panel Level change from 255 to 254 changed only BD instrument Level at byte 392 (`FF` to `FE`). Overall Kit Level at byte 16 stayed at `7F`. The same dump confirmed Gain had returned to +0.0 dB. The owner confirmed the panel restore to 255. [BD Level 254 capture](backups/tr6s-params-20261130-zZs4ys/kit-000-panel-level-254.bin)

On the main KIT page for kit 001, one VALUE click down from the maximum changed overall Level from +10.0 dB to +9.6 dB. Only byte 16 changed, from `7F` (127) to `7E` (126), across the 1,312-byte kit. A repeat at +9.6 dB matched the first capture byte for byte. The owner confirmed restoring +10.0 dB after the repeat. [Kit Level baseline](backups/tr6s-kit-level-20261130-DPM8lZ/kit-001-baseline.bin) · [+9.6 dB capture](backups/tr6s-kit-level-20261130-DPM8lZ/kit-001-plus-9-6-db-repeat.bin)

Setting overall Kit Level to 0.0 dB changed only byte 16 from `7F` (127) to `6B` (107) against the +10.0 dB baseline. The −0.5 dB dump reads `6A` (106) at byte 16 and matches both preceding dumps at every other byte. The owner confirmed restoring +10.0 dB after each capture. [0.0 dB capture](backups/tr6s-kit-level-20261130-DPM8lZ/kit-001-zero-db.bin) · [−0.5 dB capture](backups/tr6s-kit-level-20261130-DPM8lZ/kit-001-minus-0-5-db.bin)

Setting overall Kit Level to +0.5 dB changed only byte 16 from `6B` (107) to `6C` (108) against the 0.0 dB dump. The three captures around 0.0 dB show a half-decibel step per count. The owner confirmed restoring +10.0 dB. [+0.5 dB capture](backups/tr6s-kit-level-20261130-DPM8lZ/kit-001-plus-0-5-db.bin)

Setting overall Kit Level to −INF changed only byte 16 from `7F` (127) to `00` (0) against the +10.0 dB baseline. The owner confirmed restoring +10.0 dB. [+10.0 dB baseline](backups/tr6s-kit-level-20261130-DPM8lZ/kit-001-baseline.bin) · [−INF capture](backups/tr6s-kit-level-20261130-DPM8lZ/kit-001-minus-inf.bin)

One click above −INF displayed −53.0 dB. Only byte 16 changed, from `00` (0) to `01` (1). After the owner restored +10.0 dB, the fresh stopped dump for SD Reverb Send matched all 1,312 bytes of the Kit Level baseline. SD Reverb Send reads `00` at byte 447 in that dump. [−53.0 dB capture](backups/tr6s-kit-level-20261130-DPM8lZ/kit-001-minus-53-db.bin) · [SD Reverb Send baseline](backups/tr6s-sd-reverb-send-20261130-haf89y/kit-001-baseline.bin)

In INST Edit on kit 001, setting SD ReverbSend from 0 to 1 changed only byte 447 from `00` to `01`. The owner confirmed restoring 0 on the panel. [SD ReverbSend 1 capture](backups/tr6s-sd-reverb-send-20261130-haf89y/kit-001-sd-reverb-send-1.bin)

Setting SD ReverbSend to 135 changed only byte 447 from `00` to `87`. This reproduces the SD Reverb Send byte from the fresh Tone ID baseline. After the owner restored 0 on the panel, the readback matched all 1,312 bytes of the stopped baseline. [SD ReverbSend 135 capture](backups/tr6s-sd-reverb-send-20261130-haf89y/kit-001-sd-reverb-send-135.bin) · [Restore readback](backups/tr6s-sd-reverb-send-20261130-haf89y/kit-001-sd-reverb-send-restored.bin)

## Accent and Last Step captures (2026-11-30)

The stopped pattern 1-01 (`GCSES`) matched the previous session's full baseline. Selecting B changed only byte 48 from `01` to `02`. [Variation A baseline](backups/tr6s-params-20261130-zZs4ys/pattern-1-01-initial.bin) · [Variation B baseline](backups/tr6s-params-20261130-zZs4ys/pattern-1-01-B-baseline.bin)

After the owner reloaded the saved pattern 1-01, the pattern matched all 24,504 bytes of the session's initial dump. Bytes 0–15 held the panel name `GCSES` followed by ASCII spaces. The owner also confirmed that pattern 1-02 displayed `MUGS GAME`, which the dump stored at the same offset with the same padding. Both captures verify the 16-byte pattern name field. [Saved 1-01 readback](backups/tr6s-params-20261130-zZs4ys/pattern-1-01-saved-reload.bin) · [1-02 name check](backups/tr6s-params-20261130-zZs4ys/pattern-1-02-name-check.bin)

Setting `GCSES` MstrProb from 0% to −1% changed only byte 115 from `65` to `64`. The three observed values at −1%, 0%, and +1% fit a bias of 101. The owner confirmed the panel restore to 0%. Kit 001 matched its preceding dump during the −1% capture. [0% baseline](backups/tr6s-params-20261130-zZs4ys/pattern-1-01-gcses-selected.bin) · [−1% capture](backups/tr6s-params-20261130-zZs4ys/pattern-1-01-mstrprob-next.bin)

Adding Accent on pad 11 in B changed only byte 2581 from `00` to `04`. The matching byte in A is 145, which confirms the 2,436-byte stride for this Accent mask. Turning the pad back off restored all 24,504 bytes to the B baseline. [Pad 11 capture](backups/tr6s-params-20261130-zZs4ys/pattern-1-01-B-accent-pad11.bin) · [Pad restore](backups/tr6s-params-20261130-zZs4ys/pattern-1-01-B-accent-restored.bin)

Setting Accent level to 136 changed only pattern header byte 113 from `1E` to `88`. Setting the level back to 30 restored all 24,504 bytes to the B baseline. [Level 136 capture](backups/tr6s-params-20261130-zZs4ys/pattern-1-01-B-accent-level-136.bin) · [Level restore](backups/tr6s-params-20261130-zZs4ys/pattern-1-01-B-accent-level-restored.bin)

Setting variation B's Last Step to 15 changed only byte 50 from `0F` to `0E`. The values match variation A's encoding, which stores the last step minus one. Setting B back to 16 restored all 24,504 bytes to the B baseline. [B Last Step 15 capture](backups/tr6s-params-20261130-zZs4ys/pattern-1-01-B-last-step-15.bin) · [B Last Step restore](backups/tr6s-params-20261130-zZs4ys/pattern-1-01-B-last-step-restored.bin)

Setting SD's Last Step to 15 changed byte 58 from `0F` to `0E` and the track override mask at byte 70 from `20` to `22`. Bit `02` enables the SD override. The capture matched the B baseline at every other byte. [SD Last Step 15 capture](backups/tr6s-params-20261130-zZs4ys/pattern-1-01-B-sd-last-step-15.bin)

After SD was restored, setting HC's Last Step to 15 changed byte 60 from `0F` to `0E` and the track override mask at byte 70 from `20` to `28`. Bit `08` enables the HC override. The capture matched the B baseline at every other byte and confirmed the SD restore. [HC Last Step 15 capture](backups/tr6s-params-20261130-zZs4ys/pattern-1-01-B-hc-last-step-15.bin)

After HC was restored, setting CH's Last Step to 15 changed byte 61 from `0F` to `0E` and the track override mask at byte 70 from `20` to `30`. Bit `10` enables the CH override. The capture matched the B baseline at every other byte and confirmed the HC restore. The user restored CH on the panel. [CH Last Step 15 capture](backups/tr6s-params-20261130-zZs4ys/pattern-1-01-B-ch-last-step-15.bin)

The fresh Tone ID baseline is panel kit 001 (`TR-909_GCSES`), CLI slot 0. The BD record starts with `1C 00` at byte 388. MFX Rate, SD Reverb Send, and LT Level differ from the previous session's kit dump. Use the fresh dump for the tone comparison. [Tone ID baseline](backups/tr6s-params-20261130-zZs4ys/kit-000-tone-baseline.bin)

Changing BD from `909 Attack Bass` to `106 Kick` changed the Tone ID low byte at 388 from `1C` to `C8`. The candidate high byte at 389 stayed `00`. Seven other BD bytes changed at offsets 416, 417, 418, 421, 423, 425, and 428. [106 Kick capture](backups/tr6s-params-20261130-zZs4ys/kit-000-bd-106-kick.bin)

Reselecting `909 Attack Bass` restored its Tone ID bytes to `1C 00`. Seven BD parameter bytes still differed from the fresh baseline. Offsets 418, 419, 423, 425, 426, 427, and 428 went from `00` to `64`, `32`, `FF`, `C8`, `3C`, `0A`, and `40`, respectively. [Kit readback after reselecting 909 Attack Bass](backups/tr6s-params-20261130-zZs4ys/kit-000-bd-106-kick-restored.bin)

On kit 001, the owner scrolled through BD INST Edit after LFO Depth. The next item was FX Type, set to COMPRESSOR. The remaining items were Balance, Attack, Release, Thre, Gain, Ratio, and Knee. These are compressor controls.

In scratch kit 031 (`FM House`), LT exposes Flt Cutoff at 105. Setting it to 106 changed only byte 529, from `69` to `6A`. This is offset +37 in the instrument record, the same position as residual BD byte 425 in kit 001. The current inspector calls the LT byte `LT_fm_note_raw`. This capture verifies its Flt Cutoff meaning for the selected LT tone. After restoring 105, the readback matched all 1,312 bytes of the baseline. [LT baseline](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-baseline.bin) · [Flt Cutoff 106 capture](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lt-flt-cutoff-106.bin) · [Restore readback](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lt-flt-cutoff-restored.bin)

Use the tone or FX type when interpreting type-specific fields. The LT capture verifies the Flt Cutoff label at +37 for that tone. A second capture under another tone or FX type is needed to establish which meanings share a slot. Panel menu order alone gives no address mapping.

On the same LT tone in kit 031, changing Flt Reso from 20 to 21 changed only byte 530, from `14` to `15`. This verifies Flt Reso at instrument record offset +38 for this tone. The inspector currently labels the byte `LT_pitch_env_raw`. The owner confirmed restoring 20 on the panel. [Flt Reso 21 capture](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lt-flt-reso-21.bin)

The LT filter batch changed four controls with distinct before-and-after values. Flt Attack changed byte 531 from 0 to 1, Flt Decay changed byte 532 from 22 to 23, Flt Env changed byte 533 from 0 to 2, and Flt Velo changed byte 534 from 0 to 3. These are instrument record offsets +39 through +42. All other bytes matched the baseline, including Flt Cutoff at 105 and Flt Reso at 20. After the owner restored all four values, the readback matched all 1,312 bytes of the baseline. [LT filter batch](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lt-filter-batch.bin) · [Restore readback](backups/tr6s-lt-filter-20261130-9xbRMx/kit-031-lt-filter-batch-restored.bin)

After reloading the saved `GCSES` pattern, kit 001 still had the same seven BD differences. The only further change was SD Reverb Send at byte 447, which read `00` instead of `87` in the fresh tone baseline. [Kit readback after reloading the pattern](backups/tr6s-params-20261130-zZs4ys/kit-000-gcses-saved-reload.bin)

The owner reported that the BD reload shortcut was used while pattern 1-02 was selected. After switching back to `GCSES`, both pattern 1-01 and kit 001 matched their dumps from immediately after the saved pattern reload. This leaves the BD reload on kit 001 unverified. The fresh pattern dump reads `65` at byte 115 for the upcoming negative MstrProb test. [Kit 001 with GCSES selected](backups/tr6s-params-20261130-zZs4ys/kit-000-gcses-selected.bin) · [MstrProb baseline](backups/tr6s-params-20261130-zZs4ys/pattern-1-01-gcses-selected.bin)

In scratch kit 031 (`FM House`, CLI slot 30), changing BD from `FM Taste` to `Soft Pad` changed offsets 388–389 from `56 00` to `B3 01`. This confirms byte 389 as the BD Tone ID high byte. The pair reads as IDs 86 and 435 in little-endian order. Two other BD bytes changed at offsets 416 (`00` to `18`) and 417 (`18` to `C8`). [FM Taste baseline](backups/tr6s-params-20261130-zZs4ys/kit-030-bd-fm-taste-baseline.bin) · [Soft Pad capture](backups/tr6s-params-20261130-zZs4ys/kit-030-bd-soft-pad.bin)

Reselecting `FM Taste` restored its Tone ID and bytes 416–417. Eight other BD bytes differed from the original scratch-kit baseline at offsets 418, 419, 421, 423, 425, 426, 427, and 428. The new values matched the values at those offsets after reselecting `909 Attack Bass` in kit 001. [Kit readback after reselecting FM Taste](backups/tr6s-params-20261130-zZs4ys/kit-030-bd-fm-taste-reselected.bin)

In the same kit, changing SD from `Toned` to `Soft Pad` changed offsets 440–441 from `67 00` to `B3 01`. The SD Tone ID starts 52 bytes after BD's and stores the same little-endian ID 435 for `Soft Pad`. The only other changes were SD bytes 468 (`FC` to `18`) and 469 (`18` to `C8`). [SD Soft Pad capture](backups/tr6s-params-20261130-zZs4ys/kit-030-sd-soft-pad.bin)

Reselecting `Toned` restored its Tone ID and bytes 468–469. Compared with the SD test baseline, eight other SD bytes differed at offsets 470, 473–479. Scratch kit 031 is back on its original BD and SD tone selections and still has the BD and SD parameter differences recorded above. [Kit readback after reselecting Toned](backups/tr6s-params-20261130-zZs4ys/kit-030-sd-toned-reselected.bin)

## First Studio editing milestone

`tr6s edit-kit SLOT TRACK PARAMETER VALUE` edits raw Tune or Decay on an explicit slot through the ALSA sequencer. It sends a slot-addressed DT1 and verifies the full kit on readback. The JSON result includes the prior raw byte for an exact undo. `--expect` checks that the value still matches before sending. Run one Studio MIDI operation at a time because bulk replies do not identify the requested slot.

On 2026-11-29, the CLI verified kit 001 BD Tune **124 → 125 → 124** and Decay **0 → 1 → 0**. The full 1,312-byte kit matched the original after both restores. No kit selection or hardware WRITE was sent. The offline suite passed with 376 tests and 195 subtests, with 169 tests skipped. [Local hardware captures](backups/tr6s-studio-kit-edit-w6p2tl/)

Start the first six-track kit editor with `env PYTHONPATH=src python3 -m tr6s.server --kit-editor`. The browser and Codex share `kit.read_parameters` and `kit.edit_parameter`. Enter the panel kit number in the browser. Tool calls use the zero-based slot. An edit checks the last read value, sends the addressed parameter change, and verifies the whole kit. Undo uses the same operation with the before and after values reversed.

The kit-editor mode uses ALSA sequencer access and leaves legacy raw MIDI monitoring off. Extend this verified path as more kit fields and pattern operations become available. Bring the live monitor onto a compatible transport before merging the editor with live Studio controls.

In Chromium, the browser edited BD Tune from −32 to −31 and OH Decay from 127 to 128 on scratch kit 031. Independent kit dumps showed only the targeted byte changed. Each undo restored all 1,312 bytes. Live kit 001 matched its pre-test dump. [Hardware captures](backups/tr6s-studio-ui-cLG9JD/)

## Tone, Last Step, and Accent captures (2026-11-29)

The baseline is stopped pattern 1-01 (`GCSES`), variation A, with kit 001 (`TR-909_GCSES`). [Pattern baseline](backups/tr6s-tone-last-step-accent-20261129-A6BrIh/pattern-1-01-baseline.bin) · [Kit baseline](backups/tr6s-tone-last-step-accent-20261129-A6BrIh/kit-001-baseline.bin)

- **BD tone.** Moving from `909 Attack Bass` to `909 Low Bass` changed only byte 388 from `1C` to `1D`. Returning to `909 Attack Bass` restored all 1,312 bytes. The high byte and the other tracks still need direct captures. [Tone change](backups/tr6s-tone-last-step-accent-20261129-A6BrIh/kit-001-bd-909-low-bass.bin) · [Kit restore](backups/tr6s-tone-last-step-accent-20261129-A6BrIh/kit-001-restore-check.bin)
- **Last Step.** After setting variation A to 15 and all six tracks to 16, byte 49 changed from `0F` to `0E`. Bytes 59 and 62 changed from `0B` and `02` to `0F`. Byte 70 changed from `20` to `3F`. The track values fit LT and OH, with step numbers stored minus one. The bitmap fits a baseline OH override and six enabled overrides after the edit. In the earlier capture with BD at 15, byte 57 was `0E`. It returned to `0F` in the capture with BD at 16. [BD at 15](backups/tr6s-tone-last-step-accent-20261129-A6BrIh/pattern-1-01-last-step-check.bin) · [All tracks at 16](backups/tr6s-tone-last-step-accent-20261129-A6BrIh/pattern-1-01-last-step-reread.bin)

The restore checks confirmed byte 59 holds LT's length and byte 62 holds OH's length. With LT at 12 and OH at 3, their two override bits gave byte 70 the value `24`. Clearing OH changed only byte 70 to `04`. Clearing LT and re-enabling OH at 3 restored the mask to `20` and matched all 24,504 baseline bytes. CLEAR changes whether the track uses its saved length. LT follows the variation's length while its override is off, and byte 59 still holds `0B`. [LT and OH enabled](backups/tr6s-tone-last-step-accent-20261129-A6BrIh/pattern-1-01-restore-before-lt.bin) · [OH cleared](backups/tr6s-tone-last-step-accent-20261129-A6BrIh/pattern-1-01-restore-after-lt.bin) · [Full pattern restore](backups/tr6s-tone-last-step-accent-20261129-A6BrIh/pattern-1-01-last-step-restored.bin)

- **Accent.** In variation A, adding Accent on pad 3 changed only byte 144 from `11` to `15`. Turning pad 3 off and adding Accent to pad 11 changed only byte 145 from `11` to `15` against the baseline. Each pad set bit `04` in its byte. The two captures support two eight-step masks at the start of variation A, with the lowest step in each group at the low bit. Turning pad 11 off restored all 24,504 baseline bytes. Accent level and the other variations still need direct captures. [Pad 3 capture](backups/tr6s-tone-last-step-accent-20261129-A6BrIh/pattern-1-01-accent-check.bin) · [Pad 11 capture](backups/tr6s-tone-last-step-accent-20261129-A6BrIh/pattern-1-01-accent-pad11.bin) · [Accent restore](backups/tr6s-tone-last-step-accent-20261129-A6BrIh/pattern-1-01-accent-restored.bin)

## Handoff — 2026-11-29

CTRL motion is verified on BD step 1 in variation A of 1-01 (`GCSES`). The panel changed from CTRL to Attack when the value was entered. Attack **128** changed only value byte **918** (`00` → `80`) and mask byte **919** (`00` → `06`). Clearing the entry restored all 24,504 bytes to the fresh baseline. The fresh baseline differed from the November 28 Decay restore by 12 bytes. The inspector and diff now label byte 918 as `A_BD_motion_step00_ctrl`. The meaning of `06` across other CTRL assignments still needs a capture. [Baseline](backups/tr6s-ctrl-motion-tests-20261129-MVc2QU/1-01-baseline.bin) · [Attack 128](backups/tr6s-ctrl-motion-tests-20261129-MVc2QU/1-01-A-BD-01-ctrl-attack-128.bin) · [Cleared](backups/tr6s-ctrl-motion-tests-20261129-MVc2QU/1-01-A-BD-01-ctrl-cleared.bin)

On the same pattern and variation, SD step 5 showed **ReverbSend 128**. Only value byte **998** (`00` → `80`) and mask byte **999** (`00` → `02`) changed. Both captures stored the same value and produced different masks. Track, step, and assignment all differed, so the comparison leaves the source of the mask difference open. The inspector and diff now label both SD bytes. The user confirmed the panel clear, so the batch baseline can be reused. [Baseline](backups/tr6s-ctrl-comparison-auTR9B/1-01-baseline.bin) · [ReverbSend 128](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-ctrl-reverb-send-128.bin)

Changing SD's kit CTRL assignment to **DelaySend** left the cleared pattern byte-for-byte identical to the batch baseline. Entering **DelaySend 128** at the same SD step 5 stored `80` at byte **998** and `03` at byte **999**. The two edited captures differ only at byte 999 (`02` for ReverbSend, `03` for DelaySend), confirming that the mask byte encodes the CTRL assignment for these two parameters. [DelaySend baseline](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-delay-send-baseline.bin) · [DelaySend 128](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-ctrl-delay-send-128.bin)

The user confirmed that SD step 5 motion was cleared and SD's kit CTRL assignment was restored to ReverbSend. The batch baseline is available for the next panel edit.

With SD assigned to ReverbSend again, adding **Tune 0** alongside **ReverbSend 128** on SD step 5 changed only byte **996** (`00` → `80`) and mask byte **999** (`02` → `82`) compared with ReverbSend alone. Byte **998** stayed at `80`. This confirms that the Tune bit `80` can coexist with the ReverbSend assignment code `02`. The user confirmed both entries were cleared on the panel. [Combined capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-tune-0-reverb-send-128.bin)

Adding **Decay 120** to **Tune 0** and **ReverbSend 128** on SD step 5 changed only byte **997** (`00` → `78`) and mask byte **999** (`82` → `C2`). All three values coexist. The Decay bit `40`, Tune bit `80`, and ReverbSend code `02` are present together in the mask. After all three entries were cleared on the panel and B only was selected, the fresh read differed from the original A baseline only at variation selection byte **48** (`01` → `02`). [Three-control capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-tune-0-decay-120-reverb-send-128.bin) · [B baseline](backups/tr6s-ctrl-comparison-auTR9B/1-01-B-baseline.bin)

In B, turning on SD step 5 and entering **Tune 0** changed only velocity byte **2664** (`00` → `50`), Tune byte **3432** (`00` → `80`), and mask byte **3435** (`00` → `80`). The Tune and mask bytes are exactly **2,436 bytes** after the matching A bytes at 996 and 999. [B Tune capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-B-SD-05-tune-0.bin)

On returning to A, changing SD step 5 **PROB** from `----` to **50%** moved byte **230** from `00` to `05`. The B step velocity had returned to `00`, while the Tune value and mask still held `80`. After a second panel clear in B, the **60%** capture in A differed from the original baseline only at byte **230**, now `04`. The inspector and diff label this verified probability byte. The two values fit descending codes in 10-point steps. Endpoints still need a capture. [50% capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-prob-50.bin) · [60% capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-prob-60.bin)

The highest and lowest selectable **PROB** values were **90%** and **0%**. Each changed only byte **230**, to `01` and `0A` respectively. The four confirmed numeric values fit `(100 - percent) / 10`, with `00` observed for `----`. The remaining numeric codes are inferred. [90% capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-prob-90.bin) · [0% capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-prob-0.bin)

After clearing PROB and setting **SUB PROB 50%** on the same step, byte **230** changed from `00` to `50` and byte **229** changed from `00` to `02`. The `50` fits the same probability code in the high nibble. The purpose of the adjacent byte change is still open. The inspector labels the shared probability byte. [SUB PROB 50% capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-sub-prob-50.bin)

With **SUB PROB 50%** still set, adding **PROB 60%** changed only byte **230** from `50` to `54`, confirming that both codes coexist in that byte. Byte **229** stayed at `02`. Clear both probability settings and check whether byte 229 returns to its baseline along with byte 230. [Combined probability capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-prob-60-sub-prob-50.bin)

Clearing both probability settings returned byte **230** to `00`. Byte **229** remained at `02` and was the only difference from the original baseline. Check SD step 5 in SUB mode for a subdivision and remove it if present. [Probability-clear capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-probabilities-cleared.bin)

Turning off and re-adding SD step 5 returned the whole pattern to the original baseline. The pad changed from orange/yellow to normal red, and entering SUB mode showed `SUB STEP: 1/2`. An explicit 1/2 subdivision on this cleared step is the next capture to identify byte 229. [Restored pattern](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-readded.bin)

In SUB mode with 1/2 selected, the first press of the red SD step 5 turned it off and the second created a yellow step. The read differed from the restored pattern only at **229** (`00` → `02`). This verifies the sub-step byte and confirms that setting SUB PROB on the original straight step added a 1/2 subdivision. [1/2 capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-sub-step-half.bin)

Re-entering SD step 5 with **1/3** selected changed only byte **229** from `02` to `03`, confirming a second subdivision code. [1/3 capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-sub-step-third.bin)

Re-entering SD step 5 with **1/4** selected changed only byte **229** from `03` to `04`. [1/4 capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-sub-step-quarter.bin)

Re-entering SD step 5 with **FLAM** selected changed only byte **229** from `04` to `01`. The observed codes for this step are plain `00`, Flam `01`, 1/2 `02`, 1/3 `03`, and 1/4 `04`. [FLAM capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-A-SD-05-sub-step-flam.bin)

After restoring SD step 5 to a plain step, changing **PTN SETTING Flam Spacing** from **1 to 2** changed only header byte **72** (`01` → `02`) against the original batch baseline. The step is back at baseline. The inspector and diff now report raw Flam Spacing. [Flam Spacing capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-flam-spacing-2.bin)

After restoring Flam Spacing to 1, setting **PTN SETTING MstrProb** from **0% to +1%** changed only header byte **115** (`65` → `66`). The inspector and diff report the raw byte. The observed values fit a bias of 101, with negative values still unverified. [MstrProb capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-master-prob-1.bin)

After restoring MstrProb to 0%, setting **PTN SETTING ScatterType** from **1 to 2** changed only header byte **73** (`00` → `01`). The inspector and diff report the raw byte. [ScatterType capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-scatter-type-2.bin)

After restoring ScatterType to 1, setting **PTN SETTING ScatterDepth** from **1 to 2** changed only header byte **74** (`00` → `01`). The inspector and diff report the raw byte. [ScatterDepth capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-scatter-depth-2.bin)

After restoring ScatterDepth to 1, changing **PTN SETTING Scale** from **16th** to **16th (T)** changed only byte **19** (`02` → `01`). The inspector reports `16T` for this code. [16th triplet capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-scale-16th-triplet.bin)

Changing Scale to **8th (T)** changed only byte **19** against the original baseline (`02` → `00`). All four scale codes are now verified: `00` = 8th (T), `01` = 16th (T), `02` = 16th, `03` = 32nd. [8th triplet capture](backups/tr6s-ctrl-comparison-auTR9B/1-01-scale-8th-triplet.bin)

## Handoff — 2026-11-28

Pattern inspection now reports the verified tempo, kit reference, shuffle, and two scale codes. The panel captures cover variation selection for A, B, A+B, and H, individual velocity bytes across all six tracks, and Tune and Decay motion at the captured positions. The [capture record](#pattern-panel-captures) has the individual offsets and restore results.

The hardware capture ended stopped on **1-01 (`GCSES`), variation A only**. Clearing the BD step 1 Decay test restored all 24,504 bytes to the fresh Decay baseline.

The offline suite passed with 373 tests and 195 subtests passing and 169 tests skipped. The run excluded `tests/hardware`.

## Progress — 2026-11-18 (live SysEx kit fields)

- A nohup session on kit slot 0 mapped documented live SysEx DT1 addresses `10 00 <page> <param>` onto the 1,312-byte kit blob. No `TEMP_CURRENT_KIT` or pattern select was sent. Each formal probe changed one stored byte by one step, restored it, and required a whole-blob match. Session captures are in gitignored `backups/tr6s-session-20261118b/`. Final kit 0 matched the session baseline SHA-256 `9e3c179e057b3013cf4d7e6df22ded65e52a4bdb88cfa4a9b1b83ea67c91552a`.
- Results: 116 of 118 recorded probes verified (78 per-track instrument fields, 6 Inst FX parameter-1 fields, 32 kit-common header fields). The two unverified records are documented below. Pattern header writes were skipped.
- `kit.py` now exposes those verified offsets for `inspect-kit` / `diff-kit`. Bulk writers stay disabled. `pattern.py` is unchanged.

### Encodings

| Name | SysEx data bytes | Stored blob byte |
|---|---|---|
| `nibble2` | `[v // 16, v % 16]` for `v` in 0..255 | `v` (1 byte) |
| `byte1` | `[v]` (0..127 in these probes) | `v` (1 byte) |
| `fine` (delay fine tune) | nibble-encoded value in 1..201 | that value (1 byte; this kit stored 101) |
| `coarse` (delay coarse tune) | nibble-encoded `0xC9 + step`, step 0..36 | `0xC9 + step` (1 byte; this kit stored 224 = step 23) |

Two-byte 0–255 kit parameters use `nibble2`. One-byte enums and kit level use `byte1`.

### SysEx address → kit-0 offset

Instrument pages are `10`–`15` (BD, SD, LT, HC, CH, OH). Inst FX pages are `20`–`25`. Record base is `388 + 52*track`. Inst FX records start at `960 + 32*track` (the 1024-and-up tail is the 4th of eleven 32-byte slots, a TR-8S-sized leftover; bytes 960–1312 are 11×32).

**Per-track instrument record** (`10 00 1N pp`, same delta on every track):

| Param | Address | Offset | Width | Encoding |
|---|---|---|---|---|
| tune (already verified) | `1N 04` | base+2 | 1 | nibble2 (prior CC work) |
| decay (already verified) | `1N 06` | base+3 | 1 | nibble2 (prior CC work) |
| level (already verified) | `1N 08` | base+4 | 1 | nibble2 (prior CC work) |
| gain | `1N 0A` | base+5 | 1 | nibble2 |
| pan (already verified) | `1N 0C` | base+6 | 1 | nibble2 (prior work) |
| reverb send (already verified) | `1N 0E` | base+7 | 1 | nibble2 (prior work) |
| delay send (already verified) | `1N 10` | base+8 | 1 | nibble2 (prior work) |
| LFO dest | `1N 13` | base+10 | 1 | byte1 |
| LFO depth | `1N 14` | base+11 | 1 | nibble2 |
| attack / FM depth | `1N 35` | base+28 | 1 | nibble2 |
| param 0x37 | `1N 37` | base+29 | 1 | nibble2 |
| FM decay | `1N 39` | base+30 | 1 | nibble2 |
| feedback | `1N 3B` | base+31 | 1 | nibble2 |
| param 0x3F | `1N 3F` | base+33 | 1 | nibble2 |
| FM note | `1N 47` | base+37 | 1 | nibble2 |
| pitch env | `1N 49` | base+38 | 1 | nibble2 |
| pitch attack | `1N 4B` | base+39 | 1 | nibble2 |
| pitch decay | `1N 4D` | base+40 | 1 | nibble2 |

Absolute bases: BD 388, SD 440, LT 492, HC 544, CH 596, OH 648. Example: BD gain is 393, OH pitch decay is 688. Instrument gain is **not** +37; older comments that called +37 "gain" were wrong.

**Inst FX** (`10 00 2N 09`, nibble2, width 1): parameter 1 is record+5, so BD 965, SD 997, LT 1029, HC 1061, CH 1093, OH 1125.

**Kit-common header** (`10 00 pp qq`):

| Field | Address | Offset | Encoding |
|---|---|---|---|
| kit level | `00 10` | 16 | byte1 |
| colour BD..OH | `00 42`..`00 47` | 42..47 | byte1 |
| reverb type | `01 00` | 68 | byte1 |
| reverb time | `01 01` | 69 | nibble2 |
| reverb level | `01 03` | 70 | nibble2 |
| reverb predelay | `01 05` | 71 | byte1 |
| reverb lo cut | `01 06` | 72 | byte1 |
| reverb hi cut | `01 07` | 73 | byte1 |
| reverb density | `01 08` | 74 | byte1 |
| delay type | `02 00` | 108 | byte1 |
| delay sync | `02 01` | 109 | byte1 |
| delay level | `02 02` | 110 | nibble2 |
| delay time | `02 04` | 111 | nibble2 |
| delay feedback | `02 06` | 112 | nibble2 |
| delay high damp | `02 09` | 114 | byte1 |
| delay reverb send | `02 1C` | 128 | nibble2 |
| delay coarse tune | `02 1E` | 129 | coarse (`0xC9+step`) |
| delay fine tune | `02 20` | 130 | fine |
| MFX switch | `03 01` | 161 | byte1 |
| MFX control assign | `03 26` | 180 | byte1 |
| MFX balance | `03 27` | 181 | nibble2 |
| MFX rate | `03 29` | 182 | nibble2 |
| MFX depth | `03 2B` | 183 | nibble2 |
| MFX resonance | `03 2D` | 184 | nibble2 |
| MFX manual | `03 2F` | 185 | nibble2 |
| sidechain depth | `04 02` | 210 | nibble2 |
| sidechain gain | `04 04` | 211 | nibble2 |
| sidechain pan | `04 06` | 212 | nibble2 |
| sidechain reverb send | `04 08` | 213 | nibble2 |
| sidechain delay send | `04 0A` | 214 | nibble2 |
| kit LFO waveform | `05 00` | 248 | byte1 |
| kit LFO rate | `05 01` | 249 | nibble2 |
| kit LFO sync | `05 03` | 250 | byte1 |

Reverb time/level had already been confirmed by panel changes; this session confirmed them again via SysEx. Header colour bytes after OH (48+) were not probed.

### Unverified / odd findings

1. **BD Inst FX on/off** (`10 00 20 00`, `byte1`) is unverified. Writing 1 dumped a multi-byte "full report" across the BD Inst FX record (offset 960 and following bytes) instead of a single switch byte. Restoring the switch alone left leftovers; a later targeted restore (`20 00 = [0]`, then odd params `20 17`…`20 2B`) returned kit 0 to the session baseline. The switch was not re-probed and is not promoted.
2. **Kit delay coarse tune** first attempt is recorded as unverified because the session script treated the stored byte 224 as the *step*, wrote `0xC9+36 = 237`, and could not restore (encode(coarse, 224) clamps to step 36). A nibble-encoded write of 224 restored the kit. A corrected retry then verified offset 129: 224 → 223 → 224 (`0xC9+23`). The offset and encoding are promoted from that retry; the aborted record remains in `results.json` under `kit delay coarse tune (aborted bad encoding)`.

Other notes: Inst FX switch docs called it a 1-byte field that "always sends a full report". Param `1@ 3D` (would be record +32) was not in the job list. Display-value mappings (signed tune, labelled typenames, cents, etc.) are still unverified.

### Pattern header

During this session, RQ1 of `01 00 00 01` (TEMP_CURRENT_PATTERN), `01 00 00 02` (TEMP_NEXT_PATTERN), and `01 00 00 39` (General Tempo) returned no reply to the MIDI 1 reader. No current-pattern field was found then, so no pattern-header DT1 was sent and `pattern.py` was unchanged. Skip data was not touched. The later [two-port capture](notes/pi-rq1-endpoint-20261204.jsonl) received a current-pattern reply on MIDI 2; the earlier write-only conclusion does not apply to the TR-6S.


## Progress — 2026-11-18

- Read-only `inspect-pattern` and `diff-pattern` are in. They mirror kit inspection for a 24,504-byte blob, including `inspect-pattern --file`. Panel captures verify the variation selection byte for A, B, and H and five individual step bytes. OH step 3 fits the 2,436-byte block stride in A, B, and H, and OH step 4 in A is four bytes after step 3. The remaining pattern header fields, shuffle, full step and variation layout, and motion remain provisional.
- OH Pan (byte 654) and OH Delay Send (byte 656) are now verified kit fields, from E16 CC captures on kit slot 1 that each changed one byte and then restored the whole 1,312-byte blob.
- A later 2026-11-18 session verified pan, reverb send, and delay send on every remaining track (SD, LT, HC, CH) plus OH Reverb Send. Fresh full dumps of system 0, kits 0-127, and patterns 0-127 are in `backups/tr6s-baseline-20261118/` (gitignored). Native TR-6S CCs for tune/decay/level did not move kit 1 on any MIDI channel — the device was on kit 0.
- A follow-up 2026-11-18 session, with the TR-6S left on kit 0 and no `TEMP_CURRENT_KIT` or other kit/pattern select, verified native-CC tune, decay, and level on every track of **kit slot 0**. Layout matches `388 + 52*track` with tune at base+2, decay at base+3, and level at base+4. The documented receive channel is Pattern Ch 10; that channel moved kit 0 on the first probe (BD Tune).

## Progress — 2026-11-17

- Kit inspect/diff offline tests merged in PR #1 (`tests/test_tr6s_kit_inspect.py`). They cover `Kit.inspect()`, `Kit.diff()`, `inspect-kit --file`, and `diff-kit` with synthetic 1,312-byte blobs and no MIDI.
- GitHub Actions merged in PR #3 (`.github/workflows/offline-tests.yml`). It runs on pull requests and on pushes to `main`, on Python 3.12 (`requires-python` is `>=3.10`). The job never collects `tests/hardware/`.
- The inherited offline suite is repaired for the read-only TR-6S contract. Verified header, transport, and tune-offset behaviour is asserted. Tests that need unverified step, shuffle, colour, or instrument-record layouts are skipped with `not verified on TR-6S`. Tests of bulk-write serialisation are skipped with `writes disabled`.
- CI now runs the full offline suite. `OFFLINE_SCOPE` defaults to `all`, which runs `python -m pytest tests --ignore=tests/hardware`. `OFFLINE_SCOPE=verified` still runs `unittest discover -s tests -p 'test_tr6s*.py'`.
- `kit.get` and `pattern.list` (and the server pattern index) tolerate `describe()` results that no longer include per-instrument fields or variation maps.

## Where the work stands

- GitHub fork: `LeaveTheCapital/tr6s-studio`, based on `ideaCompany/tr8s-studio` commit `a62ae22`. `origin` points to the fork; `upstream` points to the TR-8S project. Current fork head before this handoff: `e7f486b`.
- See the [TR-6S Studio porting notes](docs/TR8S_STUDIO_PORT.md) and [OXI SysEx format reference](../oxi/tr6s-sysex-format.md) for protocol research. Current companion head before this handoff: `3d7b559`.
- The CLI supports `info`, `read-blob`, `inspect-kit`, `diff-kit`, `inspect-pattern`, `diff-pattern`, and the first scoped editor, `edit-kit`. The web UI, most tool commands, and pattern editing still need to be ported. `src/tr6s/transport.py` blocks bulk writes and commits.
- The user uses **`y` to mean a requested panel action is done**.

## Verified transport and environment

- Pi router: `/home/hellohenry/code/pimidi`; service `midi-router.service`. Client numbers change after reconnecting. On 2026-11-18 the ports were TR-6S MIDI 1 `28:0` and OXI E16 MIDI 1 `24:0` (E16 output routed to the TR-6S).
- The CLI uses `aseqdump`/`aplaymidi` through `src/tr6s/sequencer.py` and automatically finds TR-6S MIDI 1. Override with `TR6S_SEQ_PORT=client:port`. This coexists with the router and E16. Avoid opening raw MIDI concurrently with the sequencer route.
- Firmware tested: `1.51`, revision `0BDE`. Model ID: `00 00 00 6D`. The utility bulk reads are DT1 requests with 4-byte 7-bit index and count. Confirmed blob sizes: system **752**, pattern **24,504**, kit **1,312** bytes.
- Earlier claims that TR-6S blobs were 754/24,599/1,317 bytes were wrong: the old `aseqdump` parser counted the client number on each continuation line as payload. That parser and the docs were fixed in the companion repo. Independent raw MIDI and corrected sequencer reads agreed byte for byte.
- `read-blob` checks playing status and refuses bulk reads while the machine is playing. Do not stop the sequencer or change routes automatically.
- `/dev/snd/seq` is now available after an execution-permission change. The Pi, TR-6S, and E16 needed no reconfiguration. Firmware during that session was still `1.51`/`0BDE`, with the TR-6S stopped.
- ALSA client numbers can change. The previously observed E16 port `28:0` was an E16 **output** connected to TR-6S MIDI 1, not proof of an E16 input. Discover the E16 **input** with `aconnect -i` before sending CCs into a loaded script.

## Local captures and useful commands

Captures are ignored by Git and **not uploaded to GitHub**. They stay on this Pi only, so preserve them when changing workspaces.

- `backups/tr6s-baseline-20261116/` is the earlier session. `kit-001-candidate-baseline.bin` (identical to `e16-kit-001-fresh-baseline.bin`) is the restored kit slot 1 reference from that day, plus panel and E16 change/restore pairs. `pattern-000.bin` and `system.bin` are initial reads.
- `backups/tr6s-baseline-20261118/` is a full dump of system 0, kits 0-127, and patterns 0-127, plus the kit-1 E16 CC-session pairs (`kit-001-<track>-<field>-*.bin`, `cc-session-results.json`) and the kit-0 native CC session (`kit-000-*`, `kit0-native-cc-results.json`, `kit0-native-cc.log`).

```sh
cd /home/hellohenry/code/tr6s-studio
env PYTHONPATH=src python3 -m tr6s.cli info
env PYTHONPATH=src python3 -m tr6s.cli read-blob kit 1 /tmp/kit-001-new.bin
env PYTHONPATH=src python3 -m tr6s.cli inspect-kit 1
env PYTHONPATH=src python3 -m tr6s.cli inspect-kit 1 --file backups/tr6s-baseline-20261116/kit-001-candidate-baseline.bin
env PYTHONPATH=src python3 -m tr6s.cli diff-kit backups/tr6s-baseline-20261116/kit-001-candidate-baseline.bin /tmp/kit-001-new.bin
env PYTHONPATH=src python3 -m tr6s.cli inspect-pattern 0 --file backups/tr6s-baseline-20261116/pattern-000.bin
env PYTHONPATH=src python3 -m tr6s.cli diff-pattern backups/tr6s-baseline-20261116/pattern-000.bin /tmp/pattern-000-new.bin
PYTHONPATH=src python3 -m unittest discover -s tests -p 'test_tr6s*.py' -q
PYTHONPATH=src python3 -m pytest tests --ignore=tests/hardware -q
```

`read-blob` creates a new file and refuses to overwrite one. Check `git status --short` before work; both repositories were clean when this handoff was written.

## Verified kit blob offsets

All values below are **raw stored bytes**, not fully mapped display values. The six instrument records follow compact TR-6S order `BD, SD, LT, HC, CH, OH`, starting at byte 388 with a 52-byte stride. Each Tune offset was checked by a single panel increment and restoration on kit slot 1.

| Field | Offset | Observation |
| --- | ---: | --- |
| Reverb Time | 69 | `08` → `09` for one increment |
| Reverb Level | 70 | `00` → `01` |
| BD Tune | 390 | `7C` → `7D` |
| SD Tune | 442 | `80` → `81` |
| LT Tune | 494 | `80` → `81` |
| HC Tune | 546 | `80` → `81`; TR-8S HC would be 702 |
| CH Tune | 598 | `7B` → `7C` |
| OH Tune | 650 | `80` → `81`; TR-8S OH would be 806 |
| BD Decay | 391 | `00` → `01` |
| BD Pan | 394 | centre `80` → right `81` |
| BD Reverb Send | 395 | `00` → `01` |
| BD Delay Send | 396 | `00` → `01` |
| SD Pan | 446 | E16 ch 12 CC 40 value `63`: `80` → `7E`; value `64` restored |
| SD Reverb Send | 447 | E16 ch 12 CC 43: `41` (65) → `40`; CC cannot hit 65 (32→64, 33→66); SysEx DT1 `10 01 11 0E` value 65 restored |
| SD Delay Send | 448 | E16 ch 12 CC 44 value `111`: `E0` → `DE`; value `112` restored |
| LT Pan | 498 | E16 ch 12 CC 20: `7F` (127) → `7E`; off-grid; SysEx DT1 `10 01 12 0C` value 127 restored |
| LT Reverb Send | 499 | E16 ch 12 CC 23 value `63`: `80` → `7E`; value `64` restored |
| LT Delay Send | 500 | E16 ch 12 CC 24 value `111`: `E0` → `DE`; value `112` restored |
| HC Pan | 550 | E16 ch 12 CC 50 value `63`: `80` → `7E`; value `64` restored |
| HC Reverb Send | 551 | E16 ch 12 CC 53 value `126`: `FF` → `FC`; value `127` restored |
| HC Delay Send | 552 | E16 ch 12 CC 54: `BD` (189) → `BC`; off-grid (94→188, 95→190); SysEx DT1 `10 01 13 10` value 189 restored |
| CH Pan | 602 | E16 ch 12 CC 60 value `82`: `A6` → `A4`; value `83` restored |
| CH Reverb Send | 603 | E16 ch 12 CC 63 value `63`: `80` → `7E`; value `64` restored |
| CH Delay Send | 604 | E16 ch 12 CC 64 value `1`: `00` → `02`; value `0` restored |
| OH Pan | 654 | E16 ch 12 CC 70 value `82`: `A6` → `A4`; value `83` restored |
| OH Reverb Send | 655 | E16 ch 12 CC 73 value `63`: `80` → `7E`; value `64` restored |
| OH Delay Send | 656 | E16 ch 12 CC 74 value `111`: `E0` → `DE`; value `112` restored |
| SD Decay | 443 | native ch 10 CC 28 on current kit 0: `80` → `7E`; CC 64 restored |
| LT Decay | 495 | native ch 10 CC 47 on current kit 0: `02` → `00`; CC 1 restored |
| HC Decay | 547 | native ch 10 CC 59 on current kit 0: `80` → `7E`; CC 64 restored |
| CH Decay | 599 | native ch 10 CC 62 on current kit 0: `2A` → `28`; CC 21 restored |
| OH Decay | 651 | native ch 10 CC 81 on current kit 0: `80` → `7E`; CC 64 restored |
| BD Level | 392 | native ch 10 CC 24 on current kit 0: `00` → `02`; CC 0 restored |
| SD Level | 444 | native ch 10 CC 29 on current kit 0: `FF` → `FC`; CC 127 restored |
| LT Level | 496 | native ch 10 CC 48 on current kit 0: `00` → `02`; CC 0 restored |
| HC Level | 548 | native ch 10 CC 60 on current kit 0: `00` → `02`; CC 0 restored |
| CH Level | 600 | native ch 10 CC 63 on current kit 0: `D0` → `CE`; CC 104 restored |
| OH Level | 652 | native ch 10 CC 82 on current kit 0: `00` → `02`; CC 0 restored |

`src/tr6s/kit.py` exposes those verified reads and separately labels TR-8S-derived candidate offsets for tone ID and LFO. Do not treat candidate labels as verified. Selecting a kit can refresh fader-level bytes in the selected (and sometimes previously selected) kit; keep selection separate from a parameter diff. Native level CCs written to the *current* kit did persist through a bulk read in the kit-0 session when faders were not moved.

An earlier E16 session independently confirmed Reverb Time as well: channel 11 CC 3 value `5` changed only kit 1 byte 69 from `8` to `10`; value `4` restored the entire 1,312-byte blob.

### E16 CC scaling (2026-11-18)

Pan / reverb send / delay send are not native TR-6S CCs (Roland MIDI implementation chart). They were sent to the OXI E16 input (`24:0`) on MIDI channel 12, where the on-device Lua script converts them to kit-addressed SysEx. Note On channel 11, note 1 sets the script's `kit_number` to slot 1 (used in the SysEx address) without itself changing the TR-6S selected kit.

Scaling for these flags=0 0-255 fields is `floor(CC * 255 / 127)`, which often matches `2 * CC` in the mid range but not at the top (`CC 127` → 255). Some stored bulk bytes sit between two CC encodings (65, 127, 189). In that case a one-step CC still moved only the expected offset; the exact original byte was written back with a live-parameter SysEx DT1 `F0 41 10 00 00 00 6D 12  10 <kit> <inst> <param>  <hi-nibble> <lo-nibble>  <checksum> F7`, where inst is `10` BD … `15` OH and param is `0C` pan, `0E` reverb send, `10` delay send (also `04` tune, `06` decay, `08` level).

Native TR-6S CCs (tune/decay/level from the MIDI implementation chart) sent to TR-6S MIDI 1 on every channel 1-16 produced no kit-1 diffs, including after a documented `TEMP_CURRENT_KIT` (`01 00 00 00`) select of kit 1. The device was actually on kit 0, so those CCs could not edit slot 1. That select did refresh kit 1's LT/HC/CH/OH level bytes to the physical fader positions, matching the 2026-11-16 kit-001 baseline (`496=0`, `548=0`, `600=209`, `652=0`). Pattern 0 and system 0 were byte-identical between the 16th and 18th dumps.

### Native CCs and kit selection (2026-11-18, kit 0)

**Native CCs affect only the currently selected kit.** E16 Lua SysEx writes are addressed to a kit slot (`10 <kit> <inst> <param>`) and work regardless of which kit is selected (the earlier pan/send results on slot 1 still stand).

With the TR-6S left on kit 0 (no kit or pattern select sent), Pattern Ch 10 moved kit 0 immediately. Tune, decay, and level CCs for all six instruments each changed exactly the predicted compact-record byte and were restored. Kit 0's layout is the same `388 + 52*track` map already verified on kit 1.

Native CC scaling (MIDI implementation chart):

- Tune: stored byte = `CC * 2` (centre CC 64 → 128).
- Decay and level: stored byte = `CC * 2`, except CC 127 → 255.
- CH Tune was off-grid (stored 141; CC 70 encodes 140). The change CC still moved only offset 598; the exact byte was restored with SysEx DT1 `10 00 14 04`.

Level CCs were not overridden by physical faders during this session: every level byte moved as predicted and restored, including SD Level 255 and CH Level 208. Fader refresh was previously seen when a kit was *selected*, not when a level CC was sent to the already-current kit.

CTRL CCs (96/97/102/106/107/108 on ch 10) are assignment-dependent on this kit and were not promoted as named verified fields. All leftovers were restored; final kit 0 matched the session baseline (`sha256 9e3c179e057b3013cf4d7e6df22ded65e52a4bdb88cfa4a9b1b83ea67c91552a`). Observed mappings:

- BD CTRL CC 96 → record +28 (offset 416), scaling `CC * 2`; restored with CC 66.
- SD CTRL CC 97 → SD Reverb Send (447); restored with CC 0.
- LT CTRL CC 102 → record +28 (offset 520), off-grid 131; restored with SysEx `10 00 12 35` (companion name: Attack / TSV name: LT FM Depth).
- HC CTRL CC 106 → offset 1061, off-grid 127; restored with SysEx `10 00 23 09` (HC Inst FX Param 1). Offset 1061 sits at +5 of a 32-byte tail record starting at 1056 (tail records appear at 1024, 1056, 1088, …).
- CH CTRL CC 107 → offset 1093 (1088+5); restored with CC 29 (byte 58). Likely CH Inst FX Param 1 (`10 00 24 09`).
- OH CTRL CC 108 first moved OH record +29 (offset 677, byte 110). Restore used SysEx `10 00 15 37` for +29 and `10 00 25 09` (OH Inst FX Param 1) for tail offset 1125.

SysEx probes that were undone also confirmed instrument-record addresses already in the companion map: `0x0A` writes base+5 (Instrument Gain), `0x14` writes base+11 (LFO Depth), `0x35` writes base+28, and `0x37` writes base+29 (checked on OH). Those offsets are not yet promoted in `kit.py`.

A 2026-11-18 pre-select dump of kit 1 differed from the 16th only in those four level bytes (all 255). After the select, the final kit 1 blob matched the 16th baseline again. Kit 0 also changed at fader-related offsets when kit 1 was selected.

## Pattern mapping history

1. The initial read-only inspector and diff used the TR-8S pattern offsets from `docs/PROTOCOL.md` and the companion port notes as candidates. Diff ranges include the offset, byte count, raw and hex values, and the field label. Candidate steps use the inherited TR-8S track order `BD SD LT MT HT RS HC CH OH CC RC`.
2. Panel captures below verify tempo, kit reference, scale codes `02` and `03`, shuffle, and selected step and motion bytes. The pattern name, triplet scale codes, and full step and motion layouts still need verification.
3. Done on 2026-11-25. The panel showed pattern 1-01 (slot 0), and MIDI status confirmed that the sequencer was stopped. A fresh 24,504-byte bulk read served as the baseline.
4. Done on 2026-11-25. Turning on BD step 5 in variation A changed byte 164 from `00` to `50`. Turning on OH step 3 in variation A changed byte 476 from `00` to `50`. Each test changed one byte, and each undo restored all 24,504 bytes. Byte 476 fits OH in the sixth lane, where the inherited TR-8S candidate was `A_RS_step02_velocity`. The inspector and diff now verify the two observed offsets. Additional captures across tracks, steps, and variations are needed to establish the full step layout.
   - Follow-up on the same pattern. Turning on OH step 3 in variation B changed byte 2912 from `00` to `50`, exactly 2,436 bytes after the A offset. Turning the step off and reselecting A restored all 24,504 bytes.
   - Isolated variation selection tests changed only byte 48. A only read `01`, B only read `02`, A and B together read `03`, and H only read `80`. The inspector exposes the raw byte as `variation_selection`. The bits for C–G remain unverified.
   - With H selected, turning on OH step 3 changed only byte 17528 from `00` to `50`. That is seven strides of 2,436 bytes after A's OH step 3. Turning the step off and reselecting A restored all 24,504 bytes.
   - Turning on OH step 4 in variation A changed only byte 480 from `00` to `50`, four bytes after step 3. Turning it off restored all 24,504 bytes.

### Pattern panel captures

The 2026-11-25 session ended with 1-01 on A only, all 24,504 bytes matching the original baseline. The baseline, changed captures, and seven matching restore reads are archived locally in [backups/tr6s-pattern-tests-20261125/](backups/tr6s-pattern-tests-20261125/). That directory is gitignored.

On 2026-11-28, the fresh read of 1-01 matched the November 25 baseline. With A only selected and playback stopped, four separate panel tests each changed one byte from `00` to `50`. In capture order, HC step 3 changed byte **348**, SD step 3 changed **220**, LT step 3 changed **284**, and CH step 16 changed **464**. CH step 3 was already lit, so the last test used step 16. Each undo restored all 24,504 bytes. Together with the BD and OH captures, the offsets fit the compact six-track order and the four-byte step stride. The baseline and individual captures are in [backups/tr6s-pattern-tests-20261128-N1qu3K/](backups/tr6s-pattern-tests-20261128-N1qu3K/).

The follow-up tempo capture used the same pattern with playback stopped. In `PTN SETTING`, changing Tempo from **140.0 to 140.1 BPM** changed bytes 16–17 from `78 05` to `79 05`, matching little-endian tenths of a BPM. Only byte 16 changed. The `TempoSrc` setting was not recorded. Returning the panel to 140.0 BPM restored all 24,504 bytes. See [the tempo captures](backups/tr6s-tempo-tests-20261128-ENIq0v/).

The shuffle test used the verified 140.0 BPM restore dump as its baseline. Changing `PTN SETTING` Shuffle from **0 to +1** changed only byte **32** from `80` to `81`, matching offset binary with `0x80` as zero. Returning Shuffle to 0 restored all 24,504 bytes. See [the shuffle captures](backups/tr6s-shuffle-tests-20261128-3UdJmb/).

The scale test used the verified shuffle restore dump as its baseline. Changing `PTN SETTING` Scale from **16th to 32nd** changed only byte **19** from `02` to `03`. Returning Scale to 16th restored all 24,504 bytes. Triplet values still need panel captures. See [the scale captures](backups/tr6s-scale-tests-20261128-TYMXLj/).

The kit reference test used the verified scale restore dump as its baseline. Changing kit **001 to 002** changed only byte **18** from `01` to `02`, matching the one-based panel kit number. Returning to kit 001 restored all 24,504 bytes. See [the kit reference captures](backups/tr6s-pattern-kit-tests-20261128-TVTcst/).

The first motion test took a fresh stopped baseline on 1-01 after Motion was enabled. In TR-REC on variation A, adding Tune at **0** to **BD step 1** set bytes **916** and **919** from `00` to `80`. Changing the same Tune value to **+1** changed only byte 916 to `81`. Clearing Tune on that step returned both bytes to `00` and restored all 24,504 bytes. The observations identify the Tune value and its `0x80` presence bit for this step. See [the motion captures](backups/tr6s-motion-tests-20261128-8KVGop/).

Adding Tune at **0** to **OH step 1** in A set only bytes **1236** and **1239** from `00` to `80`. That places OH five 64-byte lanes after BD, consistent with the compact TR-6S track order. Clearing Tune restored all 24,504 bytes to the original motion baseline. See [the cleared capture](backups/tr6s-motion-tests-20261128-8KVGop/1-01-A-OH-01-tune-cleared.bin).

The Decay test used a fresh stopped baseline on 1-01, with A only selected and BD step 1 already lit. This baseline differed from the earlier Tune baseline by 12 bytes, so the restore was checked against the fresh dump. Two reads after the DECAY knob attempt matched the baseline and the step's DECAY page showed `---`. In TR-REC, holding BD step 1 and entering **120** on the DECAY page with the VALUE knob changed only byte **917** from `00` to `78` and byte **919** from `00` to `40`. Clearing Decay on that step restored all 24,504 bytes. The inspector and diff label byte 917 as `A_BD_motion_step00_decay`. [Baseline](backups/tr6s-decay-motion-tests-20261128-updKEh/1-01-baseline.bin) · [Decay 120](backups/tr6s-decay-motion-tests-20261128-updKEh/1-01-A-BD-01-decay-120-value-knob.bin) · [Cleared](backups/tr6s-decay-motion-tests-20261128-updKEh/1-01-A-BD-01-decay-cleared.bin)

The capture files are local and gitignored. To replay the Decay check from the repo root, compare the baseline with the edited blob using `diff-pattern`, then confirm that the cleared blob matches with `cmp`.

```sh
capture=backups/tr6s-decay-motion-tests-20261128-updKEh
PYTHONPATH=src python3 -m tr6s.cli diff-pattern "$capture/1-01-baseline.bin" "$capture/1-01-A-BD-01-decay-120-value-knob.bin"
cmp "$capture/1-01-baseline.bin" "$capture/1-01-A-BD-01-decay-cleared.bin"
```

### Resume at the TR-6S

For routine single-setting panel tests, take one baseline per batch and capture each edit once. After the user confirms the clear or rollback, reuse the baseline for the next edit. Do a restore read if the captured diff includes unexpected changes or the panel rollback is uncertain.

1. Confirm the display slot after power-up, stop playback, and select A only. Confirm Motion is enabled and take a baseline for the batch. Pattern 1-01 is CLI slot 0. Use a new output filename for each `read-blob pattern` capture.
2. When panel mapping resumes, change only the first letter in PTN SETTING NAME from G to H (`GCSES` → `HCSES`) and capture without saving through WRITE.
3. Promote only fields supported by the captures. Keep pattern bulk writes blocked pending broader layout coverage, backups, and a dedicated write test on a disposable slot. Upstream observed that even an uncommitted bulk send can alter a stored slot immediately.

Kit work from the 2026-11-18 SysEx session (gain, LFO dest/depth, the mapped instrument/Inst FX parameter bytes, and kit-common header fields) is now in `kit.py`. Remaining high-value kit candidates are tone selection, Inst FX on/off (unsafe to poke without a restore plan), and any still-unmapped header or record gaps. CTRL remains assignment-dependent. Individual parameter RQ1 probes gave no reply; use bulk differential reads as the established method. Pattern header mapping still needs a way to identify the current slot without sending a select.

For further E16 CC checks: send to the E16 **input** (on 2026-11-18, `24:0`; confirm with `aconnect -i`). Do not treat a previous `28:0` as that input. Set the script kit_number with Note On channel 11. Save a fresh kit slot 1 baseline, choose one mapped CC, send a nearby value, read and diff, then restore. If the stored byte is off the 7-bit CC grid, restore the exact byte with the live-parameter SysEx DT1 rather than aborting. Stop on an unexpected multi-byte diff or a failed exact restore.
