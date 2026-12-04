"""Build Studio's factory tone names from the installed TR Editor table."""

import argparse
import csv
import json
from pathlib import Path

root = Path(__file__).resolve().parents[1]
source = root.parent / "tr6s-editor/Script/ToneDetailsConfigTable.dat"
observations = json.loads((root / "notes/factory-tones/panel-observations.json").read_text())
candidates = json.loads((root / "notes/factory-tones/candidate-lookup.json").read_text())["tones"]
with (root / "notes/factory-tones/roland-preset-tones.tsv").open() as stream:
    tr6s_names = {row["name"] for row in csv.DictReader(stream, delimiter="\t")}
with source.open(encoding="utf-8-sig", newline="") as stream:
    rows = list(csv.DictReader(stream))
tones = {}
for row in rows:
    tone_id = int(row["NUMBER"]) - 1
    name = row["NAME"].strip()
    assert tone_id not in tones, tone_id
    tones[tone_id] = {"name": name, "category": row["CATEGORY"], "type": row["TYPE"]}
for observation in observations:
    tone_id = observation["tone_id"]
    assert tones[tone_id]["name"] == observation["panel_name"], observation
for key, value in candidates.items():
    assert tones[int(key)]["name"] == value["name"], key
tr6s = {key: value for key, value in tones.items() if value["name"] in tr6s_names}
assert len(tr6s) == len(tr6s_names) == 499
output = root / "notes/factory-tones/editor-tone-lookup.json"
rendered = json.dumps({str(key): tr6s[key] for key in sorted(tr6s)}, indent=2) + "\n"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--check", action="store_true")
if parser.parse_args().check:
    assert output.read_text() == rendered
else:
    output.write_text(rendered)
print(f"{len(tr6s)} TR-6S names from {len(tones)} editor entries; {len(observations)} panel and {len(candidates)} candidate names agree")
