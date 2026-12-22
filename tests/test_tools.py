"""Command-line behaviour, scopes, the test scene and the examples."""
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
sys.path.insert(0, str(SCRIPTS))

import scopes  # noqa: E402
import test_scene  # noqa: E402

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg and ffprobe not on PATH")
CLIS = ["grade_math.py", "cube_lut.py", "cdl_xml.py", "apply_grade.py", "scopes.py", "ffmpeg_colour.py",
        "test_scene.py", "blender_colour.py", "make_previews.py"]


def run(*args):
    return subprocess.run([sys.executable, *map(str, args)], capture_output=True, text=True)


@pytest.mark.parametrize("name", CLIS)
def test_help(name):
    done = run(SCRIPTS / name, "--help")
    assert done.returncode == 0, done.stderr
    assert "usage" in done.stdout.lower()


def test_vectorscope_axes_for_known_colours():
    y, cb, cr = scopes.ycbcr(np.array([[1.0, 0, 0], [0, 0, 1.0], [0.5, 0.5, 0.5]]))
    assert cr[0] == pytest.approx(0.5) and cb[1] == pytest.approx(0.5)
    assert (y[2], cb[2], cr[2]) == pytest.approx((0.5, 0.0, 0.0))


def test_levels_count_clipping():
    image = np.full((10, 10, 3), 0.5)
    image[0] = 1.0
    report = scopes.levels(image)
    assert report["clipped_high_percent"] == [10.0, 10.0, 10.0]
    assert report["max_chroma_percent"] == 0.0


def test_scene_is_deterministic_and_boxes_are_where_they_say():
    first, boxes = test_scene.render(320, 180)
    second, _ = test_scene.render(320, 180)
    assert np.array_equal(first, second)
    x, y, w, h = boxes["grey"]
    assert first[y:y + h, x:x + w].mean() == pytest.approx(0.18)


def test_scene_and_scopes_run_end_to_end(tmp_path):
    pytest.importorskip("cv2")
    assert run(SCRIPTS / "test_scene.py", "--output", tmp_path / "a.png", "--encoding", "srgb").returncode == 0
    done = run(SCRIPTS / "scopes.py", tmp_path / "a.png", "--output", tmp_path / "s.png")
    assert done.returncode == 0, done.stderr
    assert (tmp_path / "s.png").stat().st_size > 5000
    assert json.loads(done.stdout)["luma_percentiles"]["p50"] > 0


def test_missing_file_is_a_clean_error(tmp_path):
    done = run(SCRIPTS / "scopes.py", tmp_path / "nothing.png", "--stats-only")
    assert done.returncode == 2 and "no such image" in done.stderr and "Traceback" not in done.stderr


def test_drift_gate_fails_when_a_colour_moves(tmp_path):
    pytest.importorskip("cv2")
    pytest.importorskip("colour")
    import imageio_util
    imageio_util.write_image(tmp_path / "a.png", np.full((8, 8, 3), (0.2, 0.6, 0.6)))
    imageio_util.write_image(tmp_path / "b.png", np.full((8, 8, 3), (0.3, 0.6, 0.5)))
    base = [SCRIPTS / "apply_grade.py", "drift", "--before", tmp_path / "a.png", "--box", 0, 0, 8, 8, "--max", 2]
    assert run(*base, "--after", tmp_path / "a.png").returncode == 0
    assert run(*base, "--after", tmp_path / "b.png").returncode == 1


def test_balance_neutralises_a_patch_and_sets_its_level(tmp_path):
    pytest.importorskip("cv2")
    import grade_math as gm
    import imageio_util
    cast = gm.encode(np.full((8, 8, 3), (0.12, 0.10, 0.07)), "gamma24")
    imageio_util.write_image(tmp_path / "a.png", cast, 16)
    done = run(SCRIPTS / "apply_grade.py", "balance", tmp_path / "a.png", "--neutral", 0, 0, 8, 8,
               "--encoding", "gamma24", "--level", 0.18)
    assert done.returncode == 0, done.stderr
    fixed = gm.decode(gm.apply_preset(cast, json.loads(done.stdout)), "gamma24")
    assert fixed == pytest.approx(np.full((8, 8, 3), 0.18), abs=1e-4)


def test_linear_match_does_not_clip_highlights(tmp_path):
    import grade_math as gm
    image = np.full((4, 8, 3), 0.1)
    image[:, 4:] = 0.8
    np.save(tmp_path / "a.npy", image)
    done = run(SCRIPTS / "apply_grade.py", "match", "--source", tmp_path / "a.npy", "--reference", tmp_path / "a.npy",
               "--black", 0, 0, 4, 4, "--white", 4, 0, 4, 4, "--working", "linear")
    assert done.returncode == 0, done.stderr
    assert gm.apply_preset(np.full((1, 3), 5.0), json.loads(done.stdout)) == pytest.approx(np.full((1, 3), 5.0))


def test_basic_example(tmp_path):
    pytest.importorskip("cv2")
    pytest.importorskip("colour")
    done = run(ROOT / "examples" / "basic" / "run.py", "--output", tmp_path)
    assert done.returncode == 0, done.stderr + done.stdout
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["lut_vs_direct_8bit_codes"]["mean"] < 0.1


@needs_ffmpeg
def test_intermediate_example(tmp_path):
    pytest.importorskip("cv2")
    pytest.importorskip("colour")
    done = run(ROOT / "examples" / "intermediate" / "run.py", "--output", tmp_path)
    assert done.returncode == 0, done.stderr + done.stdout
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert all(v["matched_delta_e"] < 0.5 < v["unmatched_delta_e"] for v in report["match_check_patches"].values())
    assert "unknown" not in report["delivery_tags"].values()


@needs_ffmpeg
def test_advanced_example(tmp_path):
    pytest.importorskip("PyOpenColorIO")
    done = run(ROOT / "examples" / "advanced" / "run.py", "--output", tmp_path, "--frames", 3, "--size", 33)
    assert done.returncode == 0, done.stderr + done.stdout
    report = json.loads((tmp_path / "report.json").read_text(encoding="utf-8"))
    assert report["lut_error_8bit_codes_vs_float"]["mean"] < 0.5
    assert max(report["decoded_patch_error_8bit_codes"].values()) < 3


BLENDER = os.environ.get("BLENDER") or shutil.which("blender")


@pytest.mark.skipif(BLENDER is None, reason="blender not on PATH and BLENDER not set")
def test_blender_nodes_match(tmp_path):
    report = tmp_path / "nodes.json"
    done = subprocess.run([BLENDER, "-b", "-t", "4", "--python-exit-code", "1", "--python",
                           str(SCRIPTS / "blender_colour.py"), "--", "check-nodes", "--output", str(report)],
                          capture_output=True, text=True, timeout=600)
    assert done.returncode == 0, done.stdout[-2000:] + done.stderr[-2000:]
    data = json.loads(report.read_text(encoding="utf-8"))
    assert data["asc_cdl"]["max_difference"] < 1e-4
    assert data["lift_gamma_gain"]["max_difference"] < 1e-4
