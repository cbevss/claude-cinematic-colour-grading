"""Known-answer and round-trip tests for the grading maths."""
import json
import sys
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import grade_math as gm  # noqa: E402

RNG = np.random.default_rng(1)
SAMPLES = RNG.random((2000, 3))


def test_cdl_known_answer():
    # Worked by hand: SOP then Rec.709 saturation.
    #   r = (0.5*1.2 - 0.1) ** 1.0 = 0.5
    #   g = (0.25*1.0 + 0.0) ** 2.0 = 0.0625
    #   b = (0.5*0.8 + 0.1) ** 0.5 = 0.7071067811865476
    #   Y = 0.2126*0.5 + 0.7152*0.0625 + 0.0722*0.7071067811865476 = 0.20205310960167
    out = gm.cdl([[0.5, 0.25, 0.5]], slope=[1.2, 1, 0.8], offset=[-0.1, 0, 0.1], power=[1, 2, 0.5], saturation=0.5)
    sop = np.array([0.5, 0.0625, 0.7071067811865476])
    y = 0.20205310960167
    assert out[0] == pytest.approx(y + 0.5 * (sop - y), abs=1e-12)


def test_cdl_clamp_and_no_clamp_differ_only_outside_range():
    x = [[-0.2, 0.5, 1.5]]
    assert gm.cdl(x, power=2.0).tolist() == [[0.0, 0.25, 1.0]]
    assert gm.cdl(x, power=2.0, clamp=False)[0] == pytest.approx([-0.2, 0.25, 2.25])


def test_cdl_identity_and_saturation_zero_is_luma():
    assert gm.cdl(SAMPLES) == pytest.approx(SAMPLES)
    grey = gm.cdl(SAMPLES, saturation=0)
    assert grey == pytest.approx(np.repeat((SAMPLES @ gm.LUMA)[:, None], 3, 1))


def test_cdl_inverse_round_trip():
    args = dict(slope=[1.1, 0.9, 1.0], offset=[0.02, -0.01, 0.0], power=[1.2, 1.0, 0.8], saturation=1.3, clamp=False)
    x = 0.2 + SAMPLES * 0.6
    assert gm.cdl_inverse(gm.cdl(x, **args), **args) == pytest.approx(x, abs=1e-10)


@pytest.mark.parametrize("bad", [{"slope": -1}, {"power": 0}, {"saturation": -0.1}])
def test_cdl_rejects_invalid_parameters(bad):
    with pytest.raises(ValueError):
        gm.cdl(SAMPLES, **bad)


def test_lift_gamma_gain_end_points_and_conversion():
    assert gm.lift_gamma_gain([[0, 0, 0]], lift=0.1)[0] == pytest.approx([0.1] * 3)
    assert gm.lift_gamma_gain([[1, 1, 1]], lift=0.1)[0] == pytest.approx([1.0] * 3)
    assert gm.lift_gamma_gain([[1, 1, 1]], gain=0.8)[0] == pytest.approx([0.8] * 3)
    lift, gamma, gain = [0.04, -0.03, 0.0], [1.2, 0.9, 1.0], [0.95, 1.05, 1.1]
    as_cdl = gm.lgg_to_cdl(lift, gamma, gain)
    direct = gm.lift_gamma_gain(SAMPLES, lift, gamma, gain)
    assert gm.cdl(SAMPLES, **as_cdl) == pytest.approx(np.clip(direct, 0, 1), abs=1e-9)
    back = gm.cdl_to_lgg(**as_cdl)
    assert back["lift"] == pytest.approx(lift) and back["gain"] == pytest.approx(gain)
    assert back["gamma"] == pytest.approx(gamma)


@pytest.mark.parametrize("encoding,grey", [("srgb", 0.4613561), ("gamma24", 0.4894371),
                                           ("bt709", 0.4090077), ("acescct", 0.4135884)])
def test_mid_grey_code_values(encoding, grey):
    assert gm.encode(np.full((1, 3), 0.18), encoding)[0, 1] == pytest.approx(grey, abs=1e-6)


@pytest.mark.parametrize("encoding", gm.ENCODINGS)
def test_transfer_round_trip(encoding):
    lin = SAMPLES * 2
    assert gm.decode(gm.encode(lin, encoding), encoding) == pytest.approx(lin, abs=1e-6)


def test_one_stop_in_acescct_is_a_fixed_offset():
    low = gm.acescct_encode(np.array(0.18))
    assert gm.acescct_encode(np.array(0.36)) - low == pytest.approx(1 / 17.52)


def test_matrix_matches_colour_science():
    colour = pytest.importorskip("colour")
    expected = colour.matrix_RGB_to_RGB(colour.RGB_COLOURSPACES["ITU-R BT.709"],
                                        colour.RGB_COLOURSPACES["ACEScg"], "Bradford")
    assert gm.REC709_TO_AP1 == pytest.approx(expected, abs=1e-6)


@pytest.mark.parametrize("style,clamp", [("CDL_ASC", True), ("CDL_NO_CLAMP", False)])
def test_cdl_matches_opencolorio(style, clamp):
    ocio = pytest.importorskip("PyOpenColorIO")
    args = dict(slope=[1.2, 1.0, 0.8], offset=[-0.1, 0.02, 0.05], power=[1.1, 0.9, 1.3])
    transform = ocio.CDLTransform()
    transform.setSlope(args["slope"])
    transform.setOffset(args["offset"])
    transform.setPower(args["power"])
    transform.setSat(1.3)
    transform.setStyle(getattr(ocio, style))
    cpu = ocio.Config.CreateRaw().getProcessor(transform).getDefaultCPUProcessor()
    x = np.ascontiguousarray(RNG.uniform(-0.2, 1.5, (500, 3)), dtype=np.float32)
    theirs = x.copy()
    cpu.applyRGB(theirs)
    ours = gm.cdl(x, saturation=1.3, clamp=clamp, **args)
    assert np.abs(ours - theirs).max() < 2e-4


def test_neutral_gains_and_two_point_match():
    patch = np.array([[0.2, 0.18, 0.15]])
    balanced = patch * gm.neutral_gains(patch)
    assert balanced[0] == pytest.approx([float(patch[0] @ gm.LUMA)] * 3)
    reference = SAMPLES * 0.8 + 0.05
    source = (reference - [0.03, 0.0, -0.02]) / [1.1, 0.9, 1.2]
    black, white = np.argmin(reference[:, 0]), np.argmax(reference[:, 0])
    solved = gm.match_two_point([0.1] * 3, [0.9] * 3, [0.1 * 1.1 + 0.03, 0.09, 0.1], [0.9 * 1.1 + 0.03, 0.81, 1.06])
    assert solved["slope"] == pytest.approx([1.1, 0.9, 1.2])
    assert solved["offset"] == pytest.approx([0.03, 0.0, -0.02])
    assert gm.cdl(source, clamp=False, **solved)[[black, white]] == pytest.approx(reference[[black, white]])
    with pytest.raises(ValueError):
        gm.match_two_point([0.5] * 3, [0.5] * 3, [0.1] * 3, [0.9] * 3)


def test_soft_clip_is_continuous_and_bounded():
    x = np.linspace(0, 3, 3001)[:, None] * np.ones(3)
    y = gm.soft_clip(x, 0.8)[:, 0]
    assert np.all(np.diff(y) >= 0) and y.max() <= 1.0 and np.abs(np.diff(y)).max() < 0.0011
    assert y[:800] == pytest.approx(x[:800, 0])


def test_qualifier_ignores_neutrals_and_other_hues():
    matte = gm.qualifier(np.array([[0.1, 0.6, 0.65], [0.5, 0.5, 0.5], [0.7, 0.1, 0.1]]), hue=185, width=40)
    assert matte.tolist() == [1.0, 0.0, 0.0]


def test_every_look_preset_is_valid_and_matches_the_schema():
    schema = json.loads((ROOT / "templates" / "preset.schema.json").read_text(encoding="utf-8"))
    operation = schema["$defs"]["op"]
    assert set(operation["properties"]["op"]["enum"]) == set(gm.OP_KEYS)
    documented = set(operation["properties"]) - {"op", "note"}
    assert documented == set().union(*gm.OP_KEYS.values())
    looks = sorted((ROOT / "templates" / "looks").glob("*.json"))
    assert looks
    for path in looks:
        assert gm.validate_preset(json.loads(path.read_text(encoding="utf-8"))) == [], path.name


@pytest.mark.parametrize("preset", [
    {"working": "rec709", "ops": []},
    {"working": "srgb", "ops": [{"op": "vignette"}]},
    {"working": "srgb", "ops": [{"op": "cdl", "slop": 1}]},
    {"working": "srgb", "ops": [{"op": "contrast", "amount": 1.1}]},
])
def test_bad_presets_are_rejected(preset):
    assert gm.validate_preset(preset)
