# Factory tone lookup evidence

The [candidate lookup](candidate-lookup.json) assigns IDs to 429 of the 499 factory presets listed for firmware 1.50. The connected TR-6S runs 1.51. User samples are excluded. Studio does not yet consume this candidate lookup.

Of those 429 assignments, 24 match panel names and captured kit bytes. The other 405 are inferred. The 70 unassigned names are ACB tones. A complete verified catalogue is not established.

| Group | Candidate ID range | Listed tones | Captured anchors |
| --- | --- | ---: | --- |
| Original FM | 86 through 151 | 66 | FM Taste 86, Toned 103 |
| FM additions in 1.50 | 152 through 157 | 6 | FM Kick Model 152 |
| Factory samples | 181 through 521 | 341 | 626 Kick1 181, 106 Kick 200, Soft Pad 435, OSC Sine Low 451, Syn.Str 7th 521 |
| ACB | Only captured IDs are assigned | 86 | 16 captured pairs |

FM and sample candidates follow their relative order within each group in Roland's list. The original and 1.50 lists have the same sample order. The original FM order is also unchanged. Firmware 1.50 adds six FM Model tones. Only FM Kick Model has a captured ID among those additions.

The PDF's complete row order does not match stored IDs. For example, 606 Bass is the eleventh BD entry but has ID 72. ACB ordering needs more evidence. The checker does not assign names to the gap at IDs 158 through 180.

## Sources and artifacts

- [Roland's original list](https://static.roland.com/assets/media/pdf/TR-6S_PresetToneList_eng01_W.pdf) supplies the original FM and sample ordering.
- [Roland's 1.50 list](https://static.roland.com/assets/media/pdf/TR-6S_PresetToneList_eng02_W.pdf) supplies all 499 preset names, categories, and sound types.
- [The extracted table](roland-preset-tones.tsv) preserves the 1.50 PDF's reading order. Its edition column marks the six additions. Extraction used `pdftotext -raw`. The wrapped `727OpHiConga/MHC` row was joined before extraction.
- [Panel observations](panel-observations.json) preserve all 24 names, IDs, byte offsets, captured byte pairs, and blob hashes. Eighteen pairs came from the December 2 session. Six came from the earlier captures documented in [the roadmap](../../next-plan.md).
- [The builder](../../scripts/build_factory_tone_lookup.py) recreates the candidate lookup and rejects conflicts with observations. When a referenced local blob exists, it also checks the blob hash and bytes. The ignored binary captures are not required to regenerate the lookup from the recorded observations.

From the repository root, regenerate with `python3 scripts/build_factory_tone_lookup.py`. Check the saved result with `python3 scripts/build_factory_tone_lookup.py --check`.

## Hardware handoff

Kit 031 was last captured with BD 808 Bass2, SD 606 Gate Cymbal, LT FM Kick Model, HC 626 Kick1, CH OSC Sine Low, and OH Syn.Str 7th. The owner confirmed all six assignments. The session did not request hardware WRITE. The original tone selections have not been restored.

The next useful ACB batch is 808 Low Tom, 808 Noise Tom L, 808 Low Conga, 808 Full Conga, 808 Rim Shot, and 808 Claves. These test how tom, conga, and percussion variants are ordered inside the 808 block. They have not been requested or captured yet.
