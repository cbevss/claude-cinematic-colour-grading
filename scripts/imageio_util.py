"""Read and write images as float RGB arrays.

PNG, TIFF and JPEG go through OpenCV; 16-bit files keep their depth. EXR goes
through FFmpeg (found on PATH or in the FFMPEG environment variable), because the common
OpenCV wheels ship without an EXR codec. .npy holds raw float arrays.

No colour conversion happens here: values come back exactly as stored, scaled to 0..1 for
integer formats. The caller has to know the encoding.
"""
from __future__ import annotations

import os
import shutil
import subprocess
from pathlib import Path

import numpy as np


def ffmpeg_path(name="ffmpeg"):
    override = os.environ.get(name.upper())
    found = override or shutil.which(name)
    if not found:
        raise RuntimeError(f"{name} not found: put it on PATH or set the {name.upper()} environment variable")
    return found


def _cv2():
    try:
        import cv2
    except ImportError as error:
        raise RuntimeError("image files need OpenCV: python -m pip install opencv-python-headless") from error
    return cv2


def _exr_size(path):
    done = subprocess.run(
        [ffmpeg_path("ffprobe"), "-v", "error", "-select_streams", "v:0", "-show_entries",
         "stream=width,height", "-of", "csv=p=0:s=x", str(path)],
        capture_output=True, text=True, check=True)
    width, height = done.stdout.strip().split("x")[:2]
    return int(width), int(height)


def read_image(path):
    """Return float64 (height, width, 3) in RGB order."""
    path = Path(path)
    if not path.is_file():
        raise FileNotFoundError(f"no such image: {path}")
    suffix = path.suffix.lower()
    if suffix == ".npy":
        data = np.load(path, allow_pickle=False).astype(np.float64)
    elif suffix == ".exr":
        width, height = _exr_size(path)
        done = subprocess.run(
            [ffmpeg_path(), "-v", "error", "-i", str(path), "-f", "rawvideo", "-pix_fmt", "gbrpf32le", "-"],
            capture_output=True, check=True)
        planes = np.frombuffer(done.stdout, dtype="<f4").reshape(3, height, width)
        data = np.stack([planes[2], planes[0], planes[1]], axis=-1).astype(np.float64)
    else:
        cv2 = _cv2()
        raw = cv2.imdecode(np.fromfile(path, dtype=np.uint8), cv2.IMREAD_UNCHANGED)
        if raw is None:
            raise ValueError(f"cannot decode {path}")
        if raw.ndim == 2:
            raw = np.repeat(raw[..., None], 3, axis=2)
        scale = {np.uint8: 255.0, np.uint16: 65535.0}.get(raw.dtype.type, 1.0)
        data = raw[..., 2::-1].astype(np.float64) / scale
    if data.ndim != 3 or data.shape[2] < 3:
        raise ValueError(f"{path}: expected an RGB image, got shape {data.shape}")
    return data[..., :3]


def write_image(path, rgb, bits=8):
    """Write float RGB. Integer formats clip to 0..1; .npy and .exr keep the full range."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    rgb = np.asarray(rgb, dtype=np.float64)
    suffix = path.suffix.lower()
    if suffix == ".npy":
        np.save(path, rgb.astype(np.float32))
    elif suffix == ".exr":
        height, width = rgb.shape[:2]
        planes = np.stack([rgb[..., 1], rgb[..., 2], rgb[..., 0]]).astype("<f4")
        subprocess.run(
            [ffmpeg_path(), "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "gbrpf32le",
             "-s", f"{width}x{height}", "-i", "-", "-frames:v", "1", "-compression", "zip16", str(path)],
            input=planes.tobytes(), check=True, capture_output=True)
    else:
        cv2 = _cv2()
        if bits not in (8, 16):
            raise ValueError("bits must be 8 or 16")
        top = 255 if bits == 8 else 65535
        ints = np.rint(np.clip(rgb, 0, 1) * top).astype(np.uint8 if bits == 8 else np.uint16)
        params = [cv2.IMWRITE_JPEG_QUALITY, 92] if suffix in (".jpg", ".jpeg") else []
        ok, buffer = cv2.imencode(suffix, ints[..., ::-1], params)
        if not ok:
            raise ValueError(f"cannot encode {suffix}")
        buffer.tofile(path)
    return path
