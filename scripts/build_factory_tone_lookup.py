"""Build a candidate firmware 1.51 lookup and check captured panel evidence."""

import argparse
from collections import Counter
import csv
import hashlib
import json
from pathlib import Path


parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--check", action="store_true", help="check the saved lookup without writing")
args = parser.parse_args()
root = Path(__file__).resolve().parents[1]
data = root / "notes/factory-tones"
with (data / "roland-preset-tones.tsv").open() as source:
    rows = list(csv.DictReader(source, delimiter="\t"))
observations = json.loads((data / "panel-observations.json").read_text())
counts = Counter(row["type"] for row in rows)
assert counts == {"ACB": 86, "FM": 72, "SAMPLE": 341}, counts
assert len({row["name"] for row in rows}) == len(rows)
by_name = {row["name"]: row for row in rows}
lookup = {}
rules = (
    ("original_fm", 86, [row for row in rows if row["type"] == "FM" and row["edition"] == "original"]),
    ("added_fm", 152, [row for row in rows if row["type"] == "FM" and row["edition"] == "1.50"]),
    ("factory_samples", 181, [row for row in rows if row["type"] == "SAMPLE"]),
)
assert [len(group) for _, _, group in rules] == [66, 6, 341]
for rule, start, group in rules:
    for tone_id, row in enumerate(group, start):
        assert tone_id not in lookup, tone_id
        lookup[tone_id] = {
            "name": row["name"], "category": row["category"], "type": row["type"],
            "status": "inferred", "rule": rule,
        }
checked_blobs = set()
for observation in observations:
    tone_id = observation["tone_id"]
    name = observation["panel_name"]
    row = by_name[name]
    assert int.from_bytes(bytes(observation["raw_bytes"]), "little") == tone_id
    blob_path = root / observation["blob"]
    if blob_path.exists():
        blob = blob_path.read_bytes()
        assert hashlib.sha256(blob).hexdigest() == observation["sha256"], blob_path
        offset = observation["offset"]
        assert list(blob[offset:offset + 2]) == observation["raw_bytes"], observation
        checked_blobs.add(observation["blob"])
    if row["type"] == "ACB":
        assert 0 <= tone_id <= 85, observation
        if tone_id in lookup:
            assert lookup[tone_id]["name"] == name, observation
        lookup[tone_id] = {
            "name": name, "category": row["category"], "type": row["type"],
            "status": "observed", "rule": "panel_capture",
        }
    else:
        assert lookup[tone_id]["name"] == name, (observation, lookup[tone_id])
        lookup[tone_id]["status"] = "observed"
assert len({row["name"] for row in lookup.values()}) == len(lookup)
assigned_names = {row["name"] for row in lookup.values()}
unassigned = [row for row in rows if row["name"] not in assigned_names]
assert all(row["type"] == "ACB" for row in unassigned)
result = {
    "firmware": "1.51",
    "scope": "Factory presets only; candidate mapping, not a complete verified catalogue",
    "source": "https://static.roland.com/assets/media/pdf/TR-6S_PresetToneList_eng02_W.pdf",
    "original_source": "https://static.roland.com/assets/media/pdf/TR-6S_PresetToneList_eng01_W.pdf",
    "summary": {
        "listed_presets": len(rows), "assigned_ids": len(lookup),
        "observed_ids": sum(row["status"] == "observed" for row in lookup.values()),
        "inferred_ids": sum(row["status"] == "inferred" for row in lookup.values()),
        "unassigned_names": len(unassigned), "matched_panel_observations": len(observations),
    },
    "tones": {str(tone_id): lookup[tone_id] for tone_id in sorted(lookup)},
    "unassigned": unassigned,
}
output = data / "candidate-lookup.json"
rendered = json.dumps(result, indent=2) + "\n"
if args.check:
    assert output.read_text() == rendered, "Saved lookup differs; rerun the builder"
else:
    output.write_text(rendered)
print(json.dumps({**result["summary"], "capture_files_checked": len(checked_blobs)}, indent=2))
