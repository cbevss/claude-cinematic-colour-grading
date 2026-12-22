# Changelog

All notable changes to this project are documented here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/) and the project uses [Semantic Versioning](https://semver.org/).

## [1.0.0] - 2026-12-22

### Added

- Skill instructions for colour-managed grading: identification of encodings, balance, shot matching, looks, secondaries, LUT baking, delivery checks.
- NumPy grading library: transfer functions (sRGB, gamma 2.4, BT.709, ACEScct), ASC CDL with clamp and no-clamp styles and inverse, lift-gamma-gain with exact CDL conversion, soft clip, hue qualifier, two-point shot match, JSON grade presets.
- White-balance and exposure solve from a neutral patch.
- `.cube` generator, strict validator, comparer and applier with nearest, trilinear and tetrahedral interpolation, including warnings for domains FFmpeg misreads and a rewrite of Resolve-style headers.
- ASC CDL XML (`.cc`, `.ccc`, `.cdl`) import and export.
- Waveform, RGB parade and vectorscope renderer with level statistics.
- CIEDE2000 drift check for protected colours.
- FFmpeg wrapper that extracts frames, applies a LUT with explicit matrix, range and tags, and verifies lut3d against the NumPy lookup.
- Blender tool: enumerate colour management, compare view transforms, bake a view and look to a `.cube` with measured error, check the Color Balance node against the library.
- Procedural scene-linear test still, three examples, look presets, preset schema and grade brief.
