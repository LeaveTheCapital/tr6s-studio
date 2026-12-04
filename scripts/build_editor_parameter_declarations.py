"""Extract Roland's parameter declarations without interpreting TR-6S addresses."""

import argparse
import json
import re
import xml.etree.ElementTree as ET
from pathlib import Path

root = Path(__file__).resolve().parents[1]
source = root.parent / "tr6s-editor/Script/Script.xml"
raw = source.read_text(encoding="utf-8-sig")
tag = re.compile(r"<(/?)([A-Za-z][A-Za-z0-9_,\[\]-]*)>")
xml = ET.fromstring(tag.sub(lambda match: "<" + match[1] +
                           re.sub(r"[^A-Za-z0-9_.-]", "_", match[2]) + ">", raw))


def fields(node):
    result = {}
    for child in node:
        if len(child):
            continue
        result.setdefault(child.tag, []).append((child.text or "").strip())
    return {key: values[0] if len(values) == 1 else values
            for key, values in result.items()}


declarations = {}
for structure in xml.findall("structType"):
    name = structure.findtext("type")
    declarations[name] = {
        "structure": fields(structure),
        "children": [fields(child) for child in structure.findall("struct")],
        "values": [fields(value) for value in structure.findall("value")],
    }
tables = {table.findtext("name"): (table.findtext("table") or "").strip()
          for table in xml.findall("numberTable")}
output = root / "notes/editor-parameter-declarations.json"
rendered = json.dumps({"struct_types": declarations, "number_tables": tables}, indent=2) + "\n"
parser = argparse.ArgumentParser(description=__doc__)
parser.add_argument("--check", action="store_true")
if parser.parse_args().check:
    assert output.read_text() == rendered
else:
    output.write_text(rendered)
print(f"{len(declarations)} structure types, {sum(len(x['values']) for x in declarations.values())} values, {len(tables)} number tables")
