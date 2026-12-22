"""Blender colour management from the command line (background mode).

    blender -b -t 4 --python-exit-code 1 --python blender_colour.py -- report --output cm.json
    ... -- views --input scene.exr --output-dir views --view "AgX" --view "Standard"
    ... -- bake --view "AgX" --look "AgX - Medium High Contrast" --size 65 --output agx.cube
    ... -- check-nodes --output nodes.json

report       enumerate displays, views, looks, working spaces and input colour spaces
views        run a scene-linear image through view transforms, one PNG each
bake         sample a view (+ look, exposure) into a .cube. Its input is linear light passed through
             the ACEScct curve, on Rec.709 primaries (--shaper cct709) or on AP1 (--shaper acescct)
check-nodes  render the compositor Color Balance node and compare it with grade_math
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

try:
    import bpy
except ImportError:  # allows --help and import outside Blender
    bpy = None


def build_parser():
    parser = argparse.ArgumentParser(prog="blender_colour.py", description="Blender colour-management tools.")
    sub = parser.add_subparsers(dest="command", required=True)
    report = sub.add_parser("report", help="list what this Blender build offers")
    report.add_argument("--output", required=True)
    views = sub.add_parser("views", help="apply view transforms to a scene-linear image")
    views.add_argument("--input", required=True, help="EXR in linear Rec.709")
    views.add_argument("--output-dir", required=True)
    views.add_argument("--view", action="append", help="repeatable; default: Standard, AgX, ACES 2.0, Khronos")
    views.add_argument("--look", default="None")
    views.add_argument("--exposure", type=float, default=0.0)
    views.add_argument("--display", default="sRGB")
    bake = sub.add_parser("bake", help="bake a view transform to a .cube")
    bake.add_argument("--view", required=True)
    bake.add_argument("--look", default="None")
    bake.add_argument("--exposure", type=float, default=0.0)
    bake.add_argument("--display", default="sRGB")
    bake.add_argument("--size", type=int, default=65)
    bake.add_argument("--shaper", default="cct709", choices=("cct709", "acescct"),
                      help="encoding the cube expects (default cct709: ACEScct curve on Rec.709)")
    bake.add_argument("--output", required=True)
    bake.add_argument("--check", help="also compare the cube with Blender's render and write the error here")
    check = sub.add_parser("check-nodes", help="compare compositor nodes with grade_math")
    check.add_argument("--output", required=True)
    return parser


def enum_values(owner, prop):
    """Items of a dynamic enum. RNA lists none for colour management, so read the error text."""
    try:
        setattr(owner, prop, "\x01")
    except TypeError as error:
        text = str(error)
        return re.findall(r"'([^']*)'", text[text.index("not found in"):])
    raise RuntimeError(f"{prop} accepted an invalid value")


def set_view(scene, display, view, look="None", exposure=0.0):
    """Set every colour-management value a render depends on. Order matters: display, view, look."""
    scene.display_settings.display_device = display
    settings = scene.view_settings
    settings.view_transform = view
    available = enum_values(settings, "look")
    if look not in available:
        raise ValueError(f"look {look!r} is not offered for view {view!r}; available: {available}")
    settings.look = look
    settings.exposure = exposure
    settings.gamma = 1.0
    settings.use_curve_mapping = False
    settings.use_white_balance = False
    scene.render.dither_intensity = 0.0


def png_settings(scene, depth):
    image = scene.render.image_settings
    if hasattr(image, "media_type"):
        image.media_type = "IMAGE"
    image.file_format = "PNG"
    image.color_mode = "RGB"
    image.color_depth = depth


def load_pixels(path, colorspace):
    """(height, width, 3) top row first, in the file's own values when colorspace is Non-Color."""
    import numpy as np
    image = bpy.data.images.load(str(path), check_existing=False)
    image.colorspace_settings.name = colorspace
    width, height = image.size
    flat = np.empty(width * height * 4, dtype=np.float32)
    image.pixels.foreach_get(flat)
    bpy.data.images.remove(image)
    return flat.reshape(height, width, 4)[::-1, :, :3].copy()


def make_image(rgb, name="source"):
    """Float image holding linear Rec.709 values; rgb is (height, width, 3), top row first."""
    import numpy as np
    height, width = rgb.shape[:2]
    image = bpy.data.images.new(name, width, height, alpha=True, float_buffer=True)
    image.colorspace_settings.name = "Linear Rec.709"
    rgba = np.ones((height, width, 4), dtype=np.float32)
    rgba[..., :3] = rgb[::-1]
    image.pixels.foreach_set(rgba.ravel())
    return image


def command_report(args):
    scene = bpy.context.scene
    out = {"blender": bpy.app.version_string,
           "defaults": {"display": scene.display_settings.display_device,
                        "view": scene.view_settings.view_transform, "look": scene.view_settings.look,
                        "sequencer": scene.sequencer_colorspace_settings.name},
           "displays": {}}
    working = getattr(bpy.data, "colorspace", None)
    if working is not None:
        out["working_space"] = working.working_space
        out["working_spaces"] = [i.identifier for i in working.bl_rna.properties["working_space"].enum_items]
    for display in enum_values(scene.display_settings, "display_device"):
        scene.display_settings.display_device = display
        views = {}
        for view in enum_values(scene.view_settings, "view_transform"):
            scene.view_settings.view_transform = view
            views[view] = enum_values(scene.view_settings, "look")
        out["displays"][display] = views
    probe = bpy.data.images.new("probe", 1, 1)
    out["image_colour_spaces"] = enum_values(probe.colorspace_settings, "name")
    Path(args.output).write_text(json.dumps(out, indent=2) + "\n", encoding="utf-8", newline="\n")
    print("report written")


def command_views(args):
    scene = bpy.context.scene
    source = bpy.data.images.load(str(Path(args.input).resolve()))
    source.colorspace_settings.name = "Linear Rec.709"
    out = Path(args.output_dir).resolve()
    out.mkdir(parents=True, exist_ok=True)
    png_settings(scene, "8")
    for view in args.view or ["Standard", "AgX", "ACES 2.0", "Khronos PBR Neutral"]:
        set_view(scene, args.display, view, args.look, args.exposure)
        name = re.sub(r"[^a-z0-9]+", "_", view.lower()).strip("_")
        source.save_render(str(out / f"{name}.png"), scene=scene)
        print("wrote", f"{name}.png")


def command_bake(args):
    import numpy as np

    import cube_lut
    import grade_math as gm
    if not 2 <= args.size <= 65:
        raise ValueError("--size must be 2 to 65")
    scene = bpy.context.scene
    n = args.size
    nodes = cube_lut.lattice(n).reshape(n * n, n, 3)  # one row per (blue, green), red across
    linear = gm.decode(nodes, args.shaper)
    source = make_image(linear)
    set_view(scene, args.display, args.view, args.look, args.exposure)
    png_settings(scene, "16")
    with tempfile.TemporaryDirectory() as folder:
        path = Path(folder) / "lattice.png"
        source.save_render(str(path), scene=scene)
        values = load_pixels(path, "Non-Color")
    if values.shape != (n * n, n, 3):
        raise RuntimeError(f"unexpected lattice image shape {values.shape}")
    title = f"{args.view} {args.look} {args.display} from {args.shaper}".replace('"', "")
    table = np.asarray(values, dtype=np.float64).reshape(n, n, n, 3)
    cube = cube_lut.Cube(table, title=title)
    cube_lut.write_cube(Path(args.output).resolve(), cube, decimals=6)
    print("wrote LUT", n)
    if args.check:
        # Random colours from 6 stops under to 4 stops over mid grey, rendered by Blender itself.
        samples = 0.18 * 2.0 ** np.random.default_rng(0).uniform(-6, 4, (64, 256, 3))
        samples = np.asarray(samples, dtype=np.float32).astype(np.float64)
        source = make_image(samples, "samples")
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "samples.png"
            source.save_render(str(path), scene=scene)
            truth = load_pixels(path, "Non-Color")
        looked_up = cube_lut.apply_cube(cube, gm.encode(samples, args.shaper))
        difference = np.abs(looked_up - truth) * 255
        report = {"size": n, "shaper": args.shaper, "view": args.view, "look": args.look, "samples": difference.shape[0] * difference.shape[1],
                  "error_8bit_codes": {"mean": float(difference.mean()), "p99": float(np.percentile(difference, 99)),
                                       "max": float(difference.max())}}
        Path(args.check).resolve().write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
        print(json.dumps(report))


def _composite(scene, pixels, settings):
    """Run pixels through one Color Balance node and return the linear result."""
    import numpy as np
    height, width = pixels.shape[:2]
    tree = bpy.data.node_groups.new("check", "CompositorNodeTree")
    tree.interface.new_socket(name="Image", in_out="OUTPUT", socket_type="NodeSocketColor")
    source = tree.nodes.new("CompositorNodeImage")
    source.image = make_image(pixels)
    balance = tree.nodes.new("CompositorNodeColorBalance")
    sockets = {s.identifier: s for s in balance.inputs}
    for identifier, value in settings.items():
        sockets[identifier].default_value = value
    output = tree.nodes.new("NodeGroupOutput")
    tree.links.new(source.outputs["Image"], sockets["Image"])
    tree.links.new(balance.outputs[0], output.inputs[0])
    scene.compositing_node_group = tree
    scene.render.use_compositing = True
    scene.render.resolution_x, scene.render.resolution_y = width, height
    scene.render.resolution_percentage = 100
    image = scene.render.image_settings
    if hasattr(image, "media_type"):
        image.media_type = "IMAGE"
    image.file_format = "OPEN_EXR"
    image.color_mode = "RGB"
    image.color_depth = "32"
    with tempfile.TemporaryDirectory() as folder:
        scene.render.filepath = str(Path(folder) / "out.exr")
        bpy.ops.render.render(write_still=True)
        result = load_pixels(scene.render.filepath, "Linear Rec.709")
    bpy.data.node_groups.remove(tree)
    return np.asarray(result, dtype=np.float64)


def command_check_nodes(args):
    import numpy as np

    import grade_math as gm
    scene = bpy.context.scene
    scene.render.engine = "CYCLES"
    scene.cycles.device = "CPU"
    scene.cycles.samples = 1
    if scene.camera is None:
        camera = bpy.data.objects.new("camera", bpy.data.cameras.new("camera"))
        scene.collection.objects.link(camera)
        scene.camera = camera
    pixels = np.random.default_rng(0).random((8, 32, 3)) * 1.2 - 0.05
    pixels = np.asarray(pixels, dtype=np.float32).astype(np.float64)
    white = lambda rgb: (*rgb, 1.0)  # noqa: E731

    def split(values):
        """Colour sockets clamp negatives to 0, so signed offsets go through the float socket."""
        base = min(min(values), 0.0)
        return base, white(tuple(v - base for v in values))

    slope, offset, power = (1.2, 1.0, 0.85), (0.03, -0.02, 0.01), (1.1, 0.9, 1.25)
    lift, gamma, gain = (0.05, -0.02, 0.0), (1.2, 1.0, 0.8), (0.9, 1.1, 1.0)
    cases = {
        "asc_cdl": (
            {"Type": "Offset/Power/Slope (ASC-CDL)", "Base Offset": split(offset)[0], "Base Power": 1.0,
             "Base Slope": 1.0, "Color Slope": white(slope), "Color Offset": split(offset)[1],
             "Color Power": white(power)},
            gm.cdl(pixels, slope, offset, power, clamp=False),
            "no saturation, negatives clamp to 0 before power, no upper clamp; negative offsets need Base Offset"),
        "lift_gamma_gain": (
            {"Type": "Lift/Gamma/Gain", "Base Lift": 0.0, "Base Gamma": 1.0, "Base Gain": 1.0,
             "Color Lift": white([v + 1 for v in lift]), "Color Gamma": white(gamma), "Color Gain": white(gain)},
            gm.lift_gamma_gain(pixels, lift, gamma, gain),
            "Blender lift value = grade_math lift + 1"),
    }
    probe = _composite(scene, pixels, {"Type": "Offset/Power/Slope (ASC-CDL)",
                                        "Color Offset": white((-0.1, -0.1, -0.1))})
    report = {"blender": bpy.app.version_string, "pixels": pixels.shape[0] * pixels.shape[1],
              "negative_colour_offset_ignored": bool(np.abs(probe - np.maximum(pixels, 0)).max() < 1e-5)}
    for name, (settings, expected, note) in cases.items():
        got = _composite(scene, pixels, settings)
        if name == "asc_cdl":
            expected = np.power(np.maximum(pixels * slope + offset, 0.0), power)
        report[name] = {"max_difference": float(np.abs(got - expected).max()), "note": note}
    Path(args.output).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps(report))


def main(argv=None):
    if argv is None:
        argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    args = build_parser().parse_args(argv)
    if bpy is None:
        print("error: run inside Blender: blender -b --python blender_colour.py -- <command>", file=sys.stderr)
        return 2
    handlers = {"report": command_report, "views": command_views, "bake": command_bake,
                "check-nodes": command_check_nodes}
    try:
        handlers[args.command](args)
    except (OSError, ValueError, RuntimeError) as error:
        print(f"error: {error}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    code = main()
    if code:
        sys.exit(code)
