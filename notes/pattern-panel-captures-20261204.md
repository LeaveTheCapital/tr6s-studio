# Pattern panel captures, 4 December 2026

## Scope

The owner changed one panel parameter at a time on stopped pattern **1-01**, CLI slot 0. Studio read the 24,504-byte pattern with `read-blob` and compared captures with `diff-pattern`. No software edit or hardware WRITE was requested. This session did not recheck firmware; the earlier handoff reports firmware 1.51, revision 0BDE.

Offsets below are zero-based positions in the decoded pattern blob. They are not verified live SysEx parameter addresses. The XML names identify declarations in the installed editor, not proof of wire behavior.

## Confirmed observations

| Panel parameter | Editor declaration | Offset | Panel change | Raw change | Record |
| --- | --- | ---: | --- | --- | --- |
| KIT Sw | KIT REFFERENCE SW | 114 | ON to OFF | 1 to 0 | [Kit switch](kit-reference-switch-20261204.json) |
| Auto Fill Sw | AUTO FILL IN SWITCH | 107 | OFF to ON | 0 to 1 | [Fill switch](auto-fill-switch-20261204.json) |
| Auto Fill Cycle | AUTO FILL IN CYCLE | 108 | 16 to 8 | 1 to 3 | [Cycle](auto-fill-cycle-20261204.json) |
| Auto Fill Select | AUTO FILL IN SELECT | 109 | SCATTER to A | 10 to 0 | [Select](auto-fill-select-20261204.json) |
| Motion | MOTION SW | 112 | ON to OFF | 1 to 0 | [Motion switch](motion-switch-20261204.json) |

Every changed capture differs from its baseline at exactly one byte. Cycle values other than 16 and 8, and Select values other than SCATTER and A, were not tested. KIT Sw at 114 is separate from the kit number at 18.

## Capture files and restoration

All paths are relative to the repository root. The `backups/` directory is gitignored. JSON records include SHA-256 hashes so the observations remain reviewable without committing device dumps.

The following command replays the Motion comparison from saved files without accessing the device:

```sh
env PYTHONPATH=src python3 -m tr6s.cli diff-pattern backups/tr6s-auto-fill-cycle-20261204-99ypvq/motion-on-second.bin backups/tr6s-auto-fill-cycle-20261204-99ypvq/motion-off.bin
```

The expected result is one changed byte at offset 112, from 1 to 0. Each JSON record's `captures` object names the baseline, changed, and available restored files with their hashes.

| Directory under backups | Files | Restore evidence |
| --- | --- | --- |
| tr6s-kit-sw-20261204-rBjFbi | before-on.bin, changed-off.bin, restored-on.bin | Restored read matches all 24,504 baseline bytes. |
| tr6s-auto-fill-sw-20261204-PP08D7 | before-off.bin, changed-on.bin | Owner confirmed OFF. The later Cycle baseline matches the original full pattern. |
| tr6s-auto-fill-cycle-20261204-99ypvq | before-16.bin, changed-8.bin, select-a.bin | Owner confirmed Cycle 16. The Select capture differs from baseline only at 109, so Cycle at 108 is restored. |
| tr6s-auto-fill-cycle-20261204-99ypvq | select-restored-motion-check.bin | Exact full-pattern match to before-16.bin confirms Select SCATTER and earlier restores. |
| tr6s-auto-fill-cycle-20261204-99ypvq | motion-on-second.bin, motion-off.bin | Owner confirmed return to ON after the OFF capture. No final restore dump was taken. |

### Motion capture discrepancy

The first attempt to restore Select and toggle Motion produced `motion-on.bin`. It still differed from baseline only at 109, with Select A. That read did not establish a Motion change. A subsequent explicit Select restore produced `select-restored-motion-check.bin`, which matches the baseline exactly.

Pressing SHIFT + VARIATION again and reporting Motion ON produced `motion-on-second.bin`, also identical to baseline. The successful Motion observation came after the owner used VALUE to set OFF. Only byte 112 changed, from 1 to 0. Do not describe SHIFT + VARIATION alone as a verified toggle.

## Panel operations

KIT Sw is in **PTN SETTING**. Auto Fill is in the menu opened by **SHIFT + FILL IN TRIG**. The owner reported three entries in that menu, **Sw**, **Cycle**, and **Select**. Press VALUE to edit an entry and confirm the chosen value.

**SHIFT + VARIATION** opens the Motion setting. The successful capture used VALUE to change ON to OFF.

The [Owner's Manual, page 13](../../tda/docs/reference/roland-tr6s/downloads/TR-6S_Manual_eng02_W.txt) documents the fill menu. Page 16 documents Motion. For fill length, page 11 documents **SHIFT + STEP LOOP (LAST)** and selecting FILL IN 1 or FILL IN 2 after H with VALUE. That fill-length route remains untested in this session.

## State at pause

The owner confirmed the following restored settings before stopping for the night:

| Setting | Value |
| --- | --- |
| Pattern | 1-01, slot 0 |
| Transport | Stopped throughout the captures |
| KIT Sw | ON |
| Auto Fill Sw | OFF |
| Cycle | 16 |
| Select | SCATTER |
| Motion | ON, owner-confirmed restore without a final read |

No hardware WRITE was requested. A restart or pattern selection can invalidate this state. Read a fresh baseline on resume.

The next panel task is FILL IN 1 last step, followed separately by FILL IN 2. The next implementation task is to expose the five captured fields as verified reads in `pattern.py`. Live writes and full Cycle and Select enumerations remain separate verification work. See the [roadmap](../next-plan.md#resume-tomorrow).

For routine restores, proceed after the owner's confirmation. Read a restore dump only for an unexpected diff or uncertain panel value. Studio is a separate editor project, not part of live-performance preparation.
