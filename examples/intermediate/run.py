#!/usr/bin/env python3
"""Intermediate: match a mis-exposed, blue-cast second shot to the hero, grade both, deliver.

    python run.py                 writes to ./out (the video step needs FFmpeg)
"""
import argparse
import json
import shutil
import os
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))


def run(script, *args, check=True):
    done = subprocess.run([sys.executable, str(SCRIPTS / script), *map(str, args)], capture_output=True, text=True)
    if check and done.returncode:
        sys.exit(f"{script} failed:\n{done.stdout}{done.stderr}")
    return done.stdout


def main(argv=None):
    parser = argparse.ArgumentParser(description="Two-shot match, shared look, CDL and LUT handover.")
    parser.add_argument("--output", default=Path(__file__).parent / "out", type=Path)
    out = parser.parse_args(argv).output
    out.mkdir(parents=True, exist_ok=True)
    look = ROOT / "templates" / "looks" / "commercial_clean.json"

    boxes = json.loads(run("test_scene.py", "--output", out / "hero.png", "--encoding", "srgb"))
    run("test_scene.py", "--output", out / "shot_b.png", "--encoding", "srgb",
        "--exposure", "-0.55", "--cast", "0.9", "1.0", "1.16")

    run("apply_grade.py", "match", "--source", out / "shot_b.png", "--reference", out / "hero.png",
        "--black", *boxes["black"], "--white", *boxes["white"], "--working", "srgb", "--output", out / "match_b.json")
    run("apply_grade.py", "apply", "--preset", out / "match_b.json", "--input-encoding", "srgb",
        "--output", out / "balanced", out / "shot_b.png")
    run("cdl_xml.py", "export", "--preset", out / "match_b.json", "--id", "shot_b", "--output", out / "shot_b.cc")

    def region(before, after, name):
        data = json.loads(run("apply_grade.py", "drift", "--before", before, "--after", after, "--box", *boxes[name]))
        return data["regions"][0]["delta_e_2000"]

    checks = {}
    for name in ("grey", "skin", "pack"):  # none of these took part in the two-point solve
        checks[name] = {"unmatched_delta_e": region(out / "hero.png", out / "shot_b.png", name),
                        "matched_delta_e": region(out / "hero.png", out / "balanced" / "shot_b.png", name)}

    run("apply_grade.py", "apply", "--preset", look, "--input-encoding", "srgb",
        "--output", out / "graded", out / "hero.png", out / "balanced" / "shot_b.png")
    run("cube_lut.py", "generate", "--preset", look, "--input", "srgb", "--output", out / "look.cube")
    report = {"match_check_patches": checks}

    if shutil.which("ffmpeg") or os.environ.get("FFMPEG"):
        from imageio_util import ffmpeg_path
        master = out / "shot_b_balanced.mov"
        subprocess.run([ffmpeg_path(), "-v", "error", "-y", "-loop", "1", "-framerate", "25",
                        "-i", str(out / "balanced" / "shot_b.png"), "-frames:v", "25", "-vf",
                        "scale=out_color_matrix=bt709:out_range=tv,format=yuv422p10le,"
                        "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv",
                        "-c:v", "prores_ks", "-profile:v", "3", str(master)], check=True)
        run("ffmpeg_colour.py", "apply", master, out / "look.cube", out / "shot_b_graded.mp4",
            "--out-transfer", "iec61966-2-1")
        report["delivery_tags"] = json.loads(run("ffmpeg_colour.py", "probe", out / "shot_b_graded.mp4"))
        frame = out / "decoded.png"
        subprocess.run([ffmpeg_path(), "-v", "error", "-y", "-i", str(out / "shot_b_graded.mp4"), "-vf",
                        "scale=in_color_matrix=bt709:in_range=tv:flags=accurate_rnd+full_chroma_int,format=rgb24",
                        "-frames:v", "1", str(frame)], check=True)
        report["decoded_video_vs_still_delta_e"] = {
            name: region(out / "graded" / "shot_b.png", frame, name) for name in ("grey", "skin", "pack")}
    else:
        report["delivery"] = "skipped: FFmpeg not found"

    (out / "report.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
