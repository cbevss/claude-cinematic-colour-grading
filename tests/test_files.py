""".cube and CDL XML: round trips, strict parsing, interpolation and tool agreement."""
import shutil
import subprocess
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import cdl_xml  # noqa: E402
import cube_lut  # noqa: E402
import ffmpeg_colour  # noqa: E402
import grade_math as gm  # noqa: E402

HAS_FFMPEG = shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
needs_ffmpeg = pytest.mark.skipif(not HAS_FFMPEG, reason="ffmpeg and ffprobe not on PATH")
SAMPLES = np.random.default_rng(2).random((3000, 3))


def look_cube(size=17):
    preset = gm.load_preset(ROOT / "templates" / "looks" / "warm_key_cool_shadow.json")
    return cube_lut.from_preset(preset, size, "srgb")


def test_red_changes_fastest(tmp_path):
    cube = cube_lut.from_function(lambda x: x, 2)
    text = cube_lut.write_cube(tmp_path / "id.cube", cube).read_text()
    rows = [line.split() for line in text.splitlines()[1:]]
    assert [float(v) for v in rows[1]] == [1, 0, 0] and [float(v) for v in rows[4]] == [0, 0, 1]


def test_round_trip(tmp_path):
    cube = look_cube()
    cube.title = "round trip"
    back = cube_lut.read_cube(cube_lut.write_cube(tmp_path / "a.cube", cube))
    assert back.title == "round trip" and back.size == 17 and back.warnings == []
    assert back.table == pytest.approx(cube.table, abs=1e-8)


@pytest.mark.parametrize("method", ["trilinear", "tetrahedral"])
def test_interpolation_reproduces_an_affine_function(method):
    matrix = np.array([[0.7, 0.2, 0.1], [0.0, 0.9, 0.1], [0.3, 0.0, 0.7]])
    cube = cube_lut.from_function(lambda x: x @ matrix.T + 0.05, 5)
    assert cube_lut.apply_cube(cube, SAMPLES, method) == pytest.approx(SAMPLES @ matrix.T + 0.05, abs=1e-12)


def test_tetrahedral_keeps_neutrals_on_the_diagonal_nodes():
    # A cube that is wrong everywhere except on its grey diagonal.
    cube = cube_lut.from_function(lambda x: x, 2)
    cube.table[0, 0, 1] = cube.table[1, 1, 0] = 0.3
    grey = np.full((1, 3), 0.25)
    assert cube_lut.apply_cube(cube, grey, "tetrahedral")[0] == pytest.approx([0.25] * 3)
    assert cube_lut.apply_cube(cube, grey, "trilinear")[0] != pytest.approx([0.25] * 3, abs=1e-3)


@pytest.mark.parametrize("method", ["trilinear", "tetrahedral"])
def test_matches_colour_science(tmp_path, method):
    colour = pytest.importorskip("colour")
    path = cube_lut.write_cube(tmp_path / "a.cube", look_cube())
    lut = colour.read_LUT(str(path))
    interpolator = (colour.algebra.table_interpolation_trilinear if method == "trilinear"
                    else colour.algebra.table_interpolation_tetrahedral)
    theirs = lut.apply(SAMPLES, interpolator=interpolator)
    assert cube_lut.apply_cube(cube_lut.read_cube(path), SAMPLES, method) == pytest.approx(theirs, abs=1e-6)


@pytest.mark.parametrize("text,message", [
    ("0 0 0\n", "LUT_3D_SIZE"),
    ("LUT_3D_SIZE 2\n0 0 0\n", "needs 8 rows"),
    ("LUT_3D_SIZE 1\n0 0 0\n", "2 to 256"),
    ("LUT_3D_SIZE 2\nLUT_3D_SIZE 2\n", "twice"),
    ("LUT_1D_SIZE 2\n0 0 0\n1 1 1\n", "1D"),
    ("LUT_3D_SIZE 2\n" + "0 0 nan\n" * 8, "NaN"),
    ("LUT_3D_SIZE 2\n" + "0 0\n" * 8, "3 values"),
    ("LUT_3D_SIZE 2\n" + "0 0 0\n" * 8 + "TITLE \"late\"\n", "after table data"),
])
def test_parser_rejects(text, message):
    with pytest.raises(cube_lut.CubeError, match=message):
        cube_lut.parse(text)


def test_parser_warns_about_domains_ffmpeg_misreads():
    body = "0 0 0\n" * 8
    before = cube_lut.parse("DOMAIN_MAX 2 2 2\nLUT_3D_SIZE 2\n" + body)
    shifted = cube_lut.parse("LUT_3D_SIZE 2\nDOMAIN_MIN -0.1 -0.1 -0.1\n" + body)
    assert "before LUT_3D_SIZE" in before.warnings[0]
    assert "DOMAIN_MIN" in shifted.warnings[0]


def test_resolve_input_range_is_read_and_normalised(tmp_path):
    lines = cube_lut.write_cube(tmp_path / "a.cube", cube_lut.from_function(lambda x: x ** 2, 5)).read_text().split("\n")
    resolve = tmp_path / "resolve.cube"
    resolve.write_text("\r\n".join([lines[0], "LUT_3D_INPUT_RANGE 0.0 1.0", *lines[1:]]), newline="")
    cube = cube_lut.read_cube(resolve)
    assert any("Resolve extension" in w for w in cube.warnings)
    assert cube_lut.main(["normalise", str(resolve), str(tmp_path / "plain.cube")]) == 0
    plain = cube_lut.read_cube(tmp_path / "plain.cube")
    assert plain.warnings == [] and np.array_equal(plain.table, cube.table)
    resolve.write_text("\n".join([lines[0], "LUT_3D_INPUT_RANGE 0.0 2.0", *lines[1:]]))
    assert cube_lut.main(["normalise", str(resolve), str(tmp_path / "no.cube")]) == 2


def test_chained_presets_bake_like_direct_application():
    chain = [{"working": "gamma24", "ops": [{"op": "white_balance", "gains": [1.1, 1.0, 0.9]}]},
             gm.load_preset(ROOT / "templates" / "looks" / "commercial_clean.json")]
    cube = cube_lut.from_preset(chain, 9, "gamma24")
    direct = gm.apply_preset(gm.apply_preset(cube_lut.lattice(9), chain[0]), chain[1], "gamma24")
    assert cube.table == pytest.approx(np.clip(direct, 0, 1), abs=1e-9)


def test_cdl_export_records_space_and_clamp_style(tmp_path):
    preset = {"working": "acescct", "ops": [{"op": "cdl", "slope": 1.1, "clamp": False}]}
    path = cdl_xml.write(tmp_path / "a.cc", [cdl_xml.from_preset(preset, "a")])
    assert "graded in acescct, no clamp" in path.read_text(encoding="utf-8")


def test_log_encoding_is_required_for_linear_input():
    with pytest.raises(cube_lut.CubeError, match="shaper"):
        cube_lut.from_preset({"working": "linear", "ops": []}, 5, "linear")


@pytest.mark.parametrize("suffix", [".cc", ".ccc", ".cdl"])
def test_cdl_xml_round_trip(tmp_path, suffix):
    item = {"id": "shot_010", "slope": [1.1, 1.0, 0.9], "offset": [0.01, 0.0, -0.02],
            "power": [1.0, 1.05, 1.0], "saturation": 0.95}
    path = cdl_xml.write(tmp_path / f"a{suffix}", [item])
    assert cdl_xml.read(path) == [item]


def test_cdl_file_is_read_the_same_by_opencolorio(tmp_path):
    ocio = pytest.importorskip("PyOpenColorIO")
    preset = gm.load_preset(ROOT / "templates" / "looks" / "identity_cct.json")
    preset["ops"] = [{"op": "cdl", "slope": [1.1, 1, 0.9], "offset": [0.02, 0, -0.02], "saturation": 0.8}]
    path = cdl_xml.write(tmp_path / "a.cc", [cdl_xml.from_preset(preset, "a")])
    transform = ocio.FileTransform(path.as_posix())
    transform.setCDLStyle(ocio.CDL_ASC)
    cpu = ocio.Config.CreateRaw().getProcessor(transform).getDefaultCPUProcessor()
    x = np.ascontiguousarray(SAMPLES[:300], dtype=np.float32)
    theirs = x.copy()
    cpu.applyRGB(theirs)
    assert np.abs(gm.cdl(x, [1.1, 1, 0.9], [0.02, 0, -0.02], 1, 0.8) - theirs).max() < 2e-4


def test_cdl_refuses_entities_and_multi_op_presets(tmp_path):
    bad = tmp_path / "bad.cc"
    bad.write_text('<!DOCTYPE x [<!ENTITY a "b">]><ColorCorrection/>', encoding="utf-8")
    with pytest.raises(ValueError, match="DTD"):
        cdl_xml.read(bad)
    with pytest.raises(ValueError, match="exactly one"):
        cdl_xml.from_preset(gm.load_preset(ROOT / "templates" / "looks" / "commercial_clean.json"), "x")


def test_filter_chain_states_every_colour_property():
    info = {"pix_fmt": "yuv420p", "color_space": "bt709", "color_range": "tv"}
    chain = ffmpeg_colour.build_filter(info, "look.cube")
    for part in ("in_color_matrix=bt709", "in_range=tv", "format=gbrp16le", "interp=tetrahedral",
                 "out_color_matrix=bt709", "color_primaries=bt709", "color_trc=bt709"):
        assert part in chain


def test_untagged_video_is_refused():
    info = {"pix_fmt": "yuv420p", "color_space": "unknown", "color_range": "tv"}
    with pytest.raises(ValueError, match="BT.601"):
        ffmpeg_colour.build_filter(info, "look.cube")


@needs_ffmpeg
@pytest.mark.parametrize("method", ["nearest", "trilinear", "tetrahedral"])
def test_ffmpeg_lut3d_agrees_with_numpy(tmp_path, method):
    path = cube_lut.write_cube(tmp_path / "a look, v1.cube", look_cube(33))
    assert ffmpeg_colour.verify(path, method)["max_difference_16bit"] <= 2.0


@needs_ffmpeg
def test_tagged_video_keeps_neutrals_through_an_identity_lut(tmp_path):
    source, target = tmp_path / "in.mkv", tmp_path / "out.mkv"
    subprocess.run(["ffmpeg", "-v", "error", "-y", "-f", "lavfi", "-i", "color=c=0xC83C28:s=64x64:d=0.2",
                    "-vf", "scale=out_color_matrix=bt709:out_range=tv,format=yuv444p10le,"
                           "setparams=colorspace=bt709:color_primaries=bt709:color_trc=bt709:range=tv",
                    "-c:v", "ffv1", str(source)], check=True)
    lut = cube_lut.write_cube(tmp_path / "id.cube", cube_lut.from_function(lambda x: x, 17))
    subprocess.run(ffmpeg_colour.build_command(source, lut, target, "ffv1"), check=True)
    tags = ffmpeg_colour.probe(target)
    assert (tags["color_space"], tags["color_primaries"], tags["color_transfer"], tags["color_range"]) == (
        "bt709", "bt709", "bt709", "tv")

    from imageio_util import read_image
    first = read_image(ffmpeg_colour.extract_frame(source, tmp_path / "s.png"))
    still = read_image(ffmpeg_colour.extract_frame(target, tmp_path / "f.png"))
    assert still * 255 == pytest.approx(first * 255, abs=0.5)
    # The colour source hands over 8-bit YUV, so the red is a couple of codes off (200, 60, 40).
    assert still.reshape(-1, 3).mean(axis=0) * 255 == pytest.approx([200, 60, 40], abs=2.5)
    with pytest.raises(RuntimeError, match="no frame"):
        ffmpeg_colour.extract_frame(target, tmp_path / "f.png", time=99)

    def mean(path):
        raw = subprocess.run(["ffmpeg", "-v", "error", "-i", str(path), "-vf", "scale=in_color_matrix=bt709,format=rgb24",
                              "-frames:v", "1", "-f", "rawvideo", "-"], capture_output=True, check=True).stdout
        return np.frombuffer(raw, np.uint8).reshape(-1, 3).mean(axis=0)

    assert mean(target) == pytest.approx(mean(source), abs=1.0)
