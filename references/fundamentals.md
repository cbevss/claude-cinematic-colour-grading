# Fundamentals

The model the rest of the skill rests on. Numbers here are reproduced by `scripts/grade_math.py` and checked in `tests/`.

## Contents

- Scene-referred and display-referred
- Transfer functions
- Working spaces
- The order of a grade
- ASC CDL
- Lift, gamma, gain
- Contrast, pivot and saturation
- Reading scopes

## Scene-referred and display-referred

| | Scene-referred | Display-referred |
|---|---|---|
| A value means | light in the scene, proportional to radiance | a code value sent to a screen |
| Range | 0 to unbounded; 0.18 is mid grey, a specular can be 20 | 0 to 1; 1 is display white |
| Typical files | EXR from a renderer, camera log or raw after its input transform | PNG, JPEG, a finished ProRes or H.264 |
| Safe operations | exposure, white balance, blur, compositing, defocus | trims, legalising, final contrast taste |
| Reaches the screen by | a view or output transform | the display's EOTF |

The view transform is where the image gets its highlight roll-off and much of its contrast. It is a one-way, lossy step: once a highlight has been compressed to 0.95 and quantised, no grade recovers its colour. So grade before it whenever you have the scene-referred source.

A file does not announce which it is. A 16-bit PNG from a renderer is normally display-referred (the view transform is already baked in). An EXR from Blender is scene-linear in the file's working space, whatever view was selected.

## Transfer functions

| Name in the scripts | Encode (linear to code) | Where it applies |
|---|---|---|
| `srgb` | `12.92 x` for x <= 0.0031308, else `1.055 x^(1/2.4) - 0.055` | web, stills, computer monitors |
| `gamma24` | `x^(1/2.4)` | inverse of a BT.1886 reference monitor with zero black: SDR video mastering |
| `bt709` | `4.5 x` for x < 0.018, else `1.099 x^0.45 - 0.099` | the camera OETF in BT.709 |
| `acescct` | `10.5402377416545 x + 0.0729055341958355` for x <= 0.0078125, else `(log2 x + 9.72) / 17.52`, x in linear AP1 | grading log space |

Two traps:

- The BT.709 OETF and the BT.1886 EOTF are not inverses of each other. The end-to-end difference is intentional picture rendering. Do not use `bt709` to linearise a finished video for a round trip through a display-referred grade; use `gamma24`.
- A file tagged `bt709` transfer is shown differently by different players (colour-managed players on some platforms apply a lower gamma than 2.4). Judge on the reference you deliver for, and say which one that was.

18 % grey lands at: sRGB 0.4614, gamma 2.4 0.4894, BT.709 OETF 0.4090, ACEScct 0.4136.

## Working spaces

| Space | Primaries / white | Curve | Use for |
|---|---|---|---|
| Linear Rec.709 | BT.709 / D65 | linear | Blender's default working space; fine for SDR product work |
| ACEScg | AP1 / D60 | linear | rendering and compositing with saturated or wide-gamut colour |
| ACEScct | AP1 / D60 | log with a toe | grading: CDL and curves behave evenly across stops |
| `cct709` (this skill only) | BT.709 / D65 | the ACEScct curve | shaper for baked view LUTs, not a grading space |
| ACES2065-1 | AP0 / D60 | linear | interchange and archive, not for operating in |

ACEScct facts that make grading predictable, above the toe:

- One stop is `1 / 17.52 = 0.05708` in code value. An offset of 0.05708 is a one-stop exposure increase. 0.01 is 0.175 stops.
- Mid grey is 0.4136. A slope used as contrast should pivot there: `offset = 0.4136 (1 - slope)`.
- 1.0 decodes to about 223 linear, so clamping CDL at 1 does not clip any ordinary scene.

Linear Rec.709 to AP1 (Bradford adaptation, the matrix in `grade_math.REC709_TO_AP1`, agreeing with OpenColorIO 2.6):

```
0.613097  0.339523  0.047379
0.070194  0.916354  0.013452
0.020616  0.109570  0.869815
```

## The order of a grade

1. Input transform: everything into one known space.
2. Balance per shot: exposure and white balance, in linear light.
3. Match shots to a hero shot.
4. Look: the same operation on every shot.
5. Secondaries: skin, product, sky. Small and soft.
6. Output transform: view transform or ODT.
7. Display trims and legal limits.

Balance sits before the look so that one look works on every shot. If the look needs different numbers per shot, the balance is not finished.

## ASC CDL

Per channel, then across channels:

```
SOP:  v = clamp(in * slope + offset) ^ power
luma: Y = 0.2126 R + 0.7152 G + 0.0722 B          (of the SOP result)
Sat:  out = clamp(Y + saturation * (v - Y))
```

- `clamp` is to 0..1. It is part of the ASC v1.2 definition (CLF style `Fwd`).
- The no-clamp style (`FwdNoClamp`) omits both clamps and applies power only to values that are not negative.
- Defaults: slope 1, offset 0, power 1, saturation 1. Slope and saturation >= 0, power > 0.
- Ten numbers, one order. A CDL carries no colour space: the same numbers in ACEScct and in sRGB are two different grades. Always state the space.
- OpenColorIO 2.x `CDLTransform` defaults to **no clamp**; set `CDL_ASC` when you need the ASC behaviour.

What each control does to a ramp: offset shifts everything equally; slope scales from zero, so it moves white most; power bends the middle and leaves 0 and 1 where they are (power > 1 darkens).

## Lift, gamma, gain

There is no single industry formula: each application defines its own, so lift-gamma-gain values do not travel between tools. The one used here is

```
out = max(0, gain * (x + lift * (1 - x))) ^ (1 / gamma)
```

with neutral values 0, 1, 1. Blender 5.3.1's compositor Color Balance node computes the same thing with its lift value equal to this lift plus 1 (confirmed by rendering, see `compatibility.md`).

It converts exactly to CDL:

```
slope = gain * (1 - lift)      offset = gain * lift      power = 1 / gamma
```

and back: `gain = slope + offset`, `lift = offset / gain`, `gamma = 1 / power`. Send CDL, not lift-gamma-gain, to anyone else.

## Contrast, pivot and saturation

- Contrast about a pivot `p`: `out = (in - p) * c + p`. Identical to CDL slope `c`, offset `p (1 - c)`. Pivot at mid grey of the space you are in; a pivot of 0.5 in ACEScct darkens the image as contrast rises.
- Per-channel contrast raises saturation as a side effect. Check chroma after adding contrast, before adding saturation.
- Saturation here is a mix with Rec.709 luma, so it preserves luma exactly. It can push channels below 0 or above 1; clamping then shifts hue.
- A soft clip with knee `k`: `k + (1 - k)(1 - exp(-(v - k)/(1 - k)))` above the knee. Continuous in value and slope at the knee, approaches 1 without reaching it: an input of 1.0 gives `k + 0.632 (1 - k)`, so 0.963 at knee 0.9. Paper white and white graphics turn slightly grey.

## Reading scopes

All scopes here read display-encoded R'G'B'.

| Scope | Shows | Look for |
|---|---|---|
| Luma waveform | Y' per image column | black level, white level, flat tops (clipping), floor lifted or crushed |
| RGB parade | R', G', B' waveforms side by side | a cast: traces of a neutral object at different heights |
| Vectorscope | Cb (right) and Cr (up) of every pixel | cast (blob off centre), excess chroma, hue direction |

- `Y' = 0.2126 R' + 0.7152 G' + 0.0722 B'`, `Cb = (B' - Y') / 1.8556`, `Cr = (R' - Y') / 1.5748`.
- The vectorscope boxes are 75 % colour bars computed from those equations.
- The skin line (drawn at 123 degrees from +Cb, between red and yellow) is the traditional +I guide. It is a convention for "which side of orange", not a standard, and healthy skin sits around it, not on it.
- Limited-range video codes: 8-bit luma 16 to 235, chroma 16 to 240; 10-bit 64 to 940 and 64 to 960. The scripts report percentages of the decoded 0..1 RGB range, so 0 % and 100 % mean those end codes.
