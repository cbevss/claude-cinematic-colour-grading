# Sources

Claims about behaviour that no document states (FFmpeg matrix defaults, tag writing, domain handling, Blender node formulas) were measured here; see `compatibility.md`.

| Source | URL | Version or date of the source | Used for | Checked |
|---|---|---|---|---|
| ACES documentation, Common LUT Format specification (ASC_CDL process node) | https://docs.acescentral.com/clf/specification/ | current | CDL formulas, styles, clamping, luma weights | 2026-12-22 |
| ACES documentation, ACEScct | https://docs.acescentral.com/encodings/acescct/ | current (S-2016-001) | curve constants, AP1 primaries | 2026-12-22 |
| ACES documentation, Output Transforms | https://docs.acescentral.com/system-components/output-transforms/ | ACES 2 | what an output transform contains | 2026-12-22 |
| Adobe, Cube LUT Specification 1.0 (archived copy) | https://web.archive.org/web/2020/https://wwwimages2.adobe.com/content/dam/acom/en/products/speedgrade/cc/pdfs/cube-lut-specification-1.0.pdf | 1.0, September 2013 | file grammar, red-fastest order, size limits, default domain, tetrahedral recommendation | 2026-12-22 |
| OpenColorIO, Transforms API | https://opencolorio.readthedocs.io/en/latest/api/transforms.html | 2.x | CDLTransform, FileTransform, styles | 2026-12-22 |
| OpenColorIO 2.5 release notes | https://opencolorio.readthedocs.io/en/latest/releases/ocio_2_5.html | 2.5 | built-in ACES 2.0 configs | 2026-12-22 |
| FFmpeg filters documentation (lut3d, setparams, scale) | https://ffmpeg.org/ffmpeg-filters.html | current | filter options and interpolation modes | 2026-12-22 |
| FFmpeg source, libavfilter/vf_lut3d.c | https://github.com/FFmpeg/FFmpeg/blob/n9.1/libavfilter/vf_lut3d.c | n9.1 | .cube parsing and domain handling | 2026-12-22 |
| OpenColorIO source, FileFormatResolveCube.cpp | https://github.com/AcademySoftwareFoundation/OpenColorIO/blob/v2.4.0/src/OpenColorIO/fileformats/FileFormatResolveCube.cpp | v2.4.0 | Resolve `.cube` header, input range and 1D shaper syntax | 2026-12-22 |
| Blender manual, Displays and Views | https://docs.blender.org/manual/en/latest/render/color_management/displays_views.html | current | views, looks, exposure and gamma order | 2026-12-22 |
| Blender manual, Color Spaces | https://docs.blender.org/manual/en/latest/render/color_management/color_spaces.html | current | working spaces, input colour spaces | 2026-12-22 |
| Blender source, Color Balance shader | https://github.com/blender/blender/blob/v5.3.1/source/blender/compositor/shaders/library/gpu_shader_compositor_color_balance.glsl | v5.3.1 | lift-gamma-gain and offset-power-slope formulas | 2026-12-22 |
| Blender Python API, Image | https://docs.blender.org/api/current/bpy.types.Image.html | current | `save_render` with scene settings | 2026-12-22 |
| ITU-R BT.709 | https://www.itu.int/rec/R-REC-BT.709 | BT.709-6 (06/2015), in force | edition of the recommendation behind the OETF and luma coefficients | 2026-12-22 |
| ITU-R BT.1886 | https://www.itu.int/rec/R-REC-BT.1886 | BT.1886-0 (03/2011), in force | edition of the reference display EOTF | 2026-12-22 |
| W3C CSS Color 4 (sample conversion code) | https://www.w3.org/TR/css-color-4/ | current | sRGB transfer function | 2026-12-22 |
| Colour library, delta_E | https://colour.readthedocs.io/en/latest/generated/colour.delta_E.html | 0.4 | CIEDE2000 | 2026-12-22 |

The ITU pages were read for edition and status; the formulas are the standard published ones and are cross-checked by round-trip and known-value tests.
