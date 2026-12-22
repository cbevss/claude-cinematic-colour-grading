#!/usr/bin/env python3
"""Read and write ASC CDL XML (.cc, .ccc, .cdl) and convert it to grade presets.

    python cdl_xml.py export --preset grade.json --id shot_010 --output shot_010.cc
    python cdl_xml.py import shot_010.cc --working acescct --output shot_010.json

A CDL file has ten numbers and no field for the colour space. Export writes the working encoding
and the clamp style into the SOPNode Description, which readers may show but never act on.
"""
from __future__ import annotations

import argparse
import json
import sys
import xml.etree.ElementTree as ET
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import grade_math as gm  # noqa: E402

NAMESPACE = "urn:ASC:CDL:v1.01"
NEUTRAL = {"slope": [1.0, 1.0, 1.0], "offset": [0.0, 0.0, 0.0], "power": [1.0, 1.0, 1.0], "saturation": 1.0}


def _local(tag):
    return tag.rsplit("}", 1)[-1]


def _child(element, *names):
    return next((c for c in element if _local(c.tag) in names), None)


def read(path):
    """Return every ColorCorrection in the file as {id, slope, offset, power, saturation}."""
    text = Path(path).read_text(encoding="utf-8-sig")
    if "<!DOCTYPE" in text or "<!ENTITY" in text:
        raise ValueError(f"{path}: DTD and entity declarations are not accepted")
    root = ET.fromstring(text.encode("utf-8"))
    found = []
    for node in root.iter():
        if _local(node.tag) != "ColorCorrection":
            continue
        item = {"id": node.get("id", ""), **{k: (list(v) if isinstance(v, list) else v) for k, v in NEUTRAL.items()}}
        sop = _child(node, "SOPNode", "SopNode")
        sat = _child(node, "SatNode", "SATNode")
        for name in ("Slope", "Offset", "Power"):
            value = _child(sop, name) if sop is not None else None
            if value is not None:
                numbers = [float(v) for v in (value.text or "").split()]
                if len(numbers) != 3:
                    raise ValueError(f"{path}: {name} needs three numbers")
                item[name.lower()] = numbers
        value = _child(sat, "Saturation") if sat is not None else None
        if value is not None:
            item["saturation"] = float(value.text)
        found.append(item)
    if not found:
        raise ValueError(f"{path}: no ColorCorrection element")
    return found


def _correction(item):
    node = ET.Element("ColorCorrection", id=item.get("id") or "cc001")
    sop = ET.SubElement(node, "SOPNode")
    if item.get("description"):
        ET.SubElement(sop, "Description").text = item["description"]
    for name in ("Slope", "Offset", "Power"):
        ET.SubElement(sop, name).text = " ".join(f"{v:.6g}" for v in item[name.lower()])
    sat = ET.SubElement(node, "SatNode")
    ET.SubElement(sat, "Saturation").text = f"{item['saturation']:.6g}"
    return node


def write(path, corrections):
    """Write .cc (exactly one correction), .ccc (collection) or .cdl (decision list)."""
    path = Path(path)
    suffix = path.suffix.lower()
    if suffix == ".cc":
        if len(corrections) != 1:
            raise ValueError("a .cc file holds exactly one correction; use .ccc or .cdl")
        root = _correction(corrections[0])
    elif suffix == ".ccc":
        root = ET.Element("ColorCorrectionCollection", xmlns=NAMESPACE)
        root.extend(_correction(c) for c in corrections)
    elif suffix == ".cdl":
        root = ET.Element("ColorDecisionList", xmlns=NAMESPACE)
        for item in corrections:
            ET.SubElement(root, "ColorDecision").append(_correction(item))
    else:
        raise ValueError("output must end in .cc, .ccc or .cdl")
    ET.indent(root)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(ET.tostring(root, encoding="utf-8", xml_declaration=True) + b"\n")
    return path


def from_preset(preset, ident):
    """The preset must be expressible as one CDL: a single cdl or lgg op and nothing else."""
    ops = preset["ops"]
    if len(ops) != 1 or ops[0]["op"] not in ("cdl", "lgg"):
        raise ValueError("only a preset with exactly one 'cdl' or 'lgg' op can become a CDL file; "
                         "bake anything richer to a .cube with cube_lut.py")
    args = {k: v for k, v in ops[0].items() if k not in ("op", "note")}
    if ops[0]["op"] == "lgg":
        args = gm.lgg_to_cdl(**args)
    style = "ASC clamp" if args.pop("clamp", ops[0]["op"] == "cdl") else "no clamp"
    item = {"id": ident, "description": f"graded in {preset['working']}, {style}"}
    for key in ("slope", "offset", "power"):
        value = args.get(key, NEUTRAL[key])
        item[key] = [value] * 3 if isinstance(value, (int, float)) else list(value)
    item["saturation"] = float(args.get("saturation", 1.0))
    return item


def to_preset(item, working):
    return {"name": item["id"], "working": working,
            "ops": [{"op": "cdl", **{k: item[k] for k in ("slope", "offset", "power", "saturation")}}]}


def main(argv=None):
    parser = argparse.ArgumentParser(description="ASC CDL XML import and export.")
    sub = parser.add_subparsers(dest="command", required=True)
    exp = sub.add_parser("export", help="preset JSON to .cc/.ccc/.cdl")
    exp.add_argument("--preset", required=True)
    exp.add_argument("--id", default="shot_001")
    exp.add_argument("--output", required=True)
    imp = sub.add_parser("import", help="CDL XML to preset JSON")
    imp.add_argument("file")
    imp.add_argument("--working", required=True, choices=gm.ENCODINGS, help="encoding the CDL was graded in")
    imp.add_argument("--id", help="which correction, when the file holds several")
    imp.add_argument("--output")
    args = parser.parse_args(argv)
    try:
        if args.command == "export":
            write(args.output, [from_preset(gm.load_preset(args.preset), args.id)])
        else:
            items = read(args.file)
            if args.id:
                items = [i for i in items if i["id"] == args.id]
            if len(items) != 1:
                raise ValueError("pick one correction with --id; found: " + ", ".join(i["id"] for i in read(args.file)))
            text = json.dumps(to_preset(items[0], args.working), indent=2) + "\n"
            if args.output:
                Path(args.output).write_text(text, encoding="utf-8", newline="\n")
            else:
                print(text, end="")
    except (OSError, ValueError, ET.ParseError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    sys.exit(main())
