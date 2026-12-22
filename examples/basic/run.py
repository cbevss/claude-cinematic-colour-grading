#!/usr/bin/env python3
"""Basic: apply one look to one still, bake it to a .cube, and prove the two agree.

    python run.py                 writes to ./out
    python run.py --output DIR
"""
import argparse
import json
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))


def run(script, *args):
    done = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True)
    if done.returncode:
        sys.exit(f"{script} failed:\n{done.stdout}{done.stderr}")
    return done.stdout


def main(argv=None):
    parser = argparse.ArgumentParser(description="One still, one look, one LUT.")
    parser.add_argument("--output", default=Path(__file__).parent / "out", type=Path)
    out = parser.parse_args(argv).output
    out.mkdir(parents=True, exist_ok=True)
    look = ROOT / "templates" / "looks" / "warm_key_cool_shadow.json"

    boxes = json.loads(run("test_scene.py", "--output", out / "before.png", "--encoding", "srgb"))
    run("apply_grade.py", "apply", "--preset", look, "--input-encoding", "srgb",
        "--output", out / "direct", "--bits", "16", out / "before.png")
    run("cube_lut.py", "generate", "--preset", look, "--size", "33", "--input", "srgb",
        "--output", out / "look.cube")
    run("cube_lut.py", "apply", out / "look.cube", out / "before.png", out / "via_lut.png", "--bits", "16")

    for name, path in (("before", out / "before.png"), ("after", out / "direct" / "before.png")):
        run("scopes.py", path, "--output", out / f"{name}_scopes.png", "--json", out / f"{name}_levels.json")

    from imageio_util import read_image
    import numpy as np
    error = np.abs(read_image(out / "direct" / "before.png") - read_image(out / "via_lut.png")) * 255
    drift = json.loads(run("apply_grade.py", "drift", "--before", out / "before.png",
                           "--after", out / "direct" / "before.png",
                           "--box", *boxes["pack"], "--box", *boxes["skin"]))
    report = {
        "lut": json.loads(run("cube_lut.py", "validate", out / "look.cube", "--strict")),
        "lut_vs_direct_8bit_codes": {"mean": round(float(error.mean()), 3),
                                     "p99.9": round(float(np.percentile(error, 99.9)), 3),
                                     "max": round(float(error.max()), 3)},
        "protected_pack_then_skin": drift["regions"],
    }
    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
