"""Load small public cover images and assemble an offline numbered contact sheet."""
from __future__ import annotations

import math
import shutil
import struct
import subprocess
import threading
import zlib
from concurrent.futures import ThreadPoolExecutor
from urllib.parse import urlsplit, urlunsplit

from . import steam, visual

WIDTH, HEIGHT = 320, 180
FFMPEG = shutil.which("ffmpeg")
SIZE_LIMIT = 6_500_000
# Bitmap numerals keep the sheet independent of OS fonts and FFmpeg drawtext.
GLYPHS = ("75557", "26227", "71747", "71717", "55711",
          "74717", "74757", "71111", "75757", "75717")


def thumbnail_url(url):
    if not steam.media_url(url):
        raise steam.Problem("没有受支持的 Steam 预览图。")
    u = urlsplit(url)
    params = f"imw={WIDTH}&imh={HEIGHT}&ima=fit&impolicy=Letterbox&imcolor=%23000000&letterbox=true"
    return urlunsplit((u.scheme, u.netloc, u.path, params, ""))


def image_format(data):
    if data.startswith((b"GIF87a", b"GIF89a")):
        return "gif", "gif"
    if data.startswith(b"\xff\xd8\xff"):
        return "jpeg_pipe", "jpg"
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "png_pipe", "png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "webp_pipe", "webp"
    raise steam.Problem("不支持的预览格式。")


def decode(data, fmt, *, sample=False):
    scale = (f"scale={WIDTH}:{HEIGHT}:force_original_aspect_ratio=decrease,"
             f"pad={WIDTH}:{HEIGHT}:(ow-iw)/2:(oh-ih)/2:black,setsar=1")
    if sample:
        # Include early frames of short GIFs as well as widely spaced later ones.
        wanted = (0, 3, 9, 18, 30, 45, 65, 90, 120)
        scale += ",select='" + "+".join(f"eq(n,{i})" for i in wanted) + "'"
    elif fmt == "gif":
        scale += ",thumbnail=n=15"
    cmd = [FFMPEG, "-v", "error", "-nostdin", "-protocol_whitelist", "pipe",
           "-max_alloc", "96000000", "-threads", "1", "-f", fmt, "-i", "pipe:0",
           "-filter_threads", "1", "-vf", scale, "-an", "-sn",
           *(["-fps_mode", "passthrough"] if sample else []),
           "-frames:v", str(len(wanted)) if sample else "1",
           "-f", "rawvideo", "-pix_fmt", "rgb24", "pipe:1"]
    try:
        run = subprocess.run(cmd, input=data, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
                             timeout=10, check=True)
    except (subprocess.SubprocessError, OSError) as exc:
        raise steam.Problem("FFmpeg 读图失败。") from exc
    stride = WIDTH * HEIGHT * 3
    if not run.stdout or len(run.stdout) % stride:
        raise steam.Problem("未得到可用的预览帧。")
    if sample:
        return [run.stdout[i:i+stride] for i in range(0, len(run.stdout), stride)]
    return run.stdout


def png(width, height, pixels):
    """Encode tightly packed 8-bit RGB rows with a small, standard PNG writer."""
    def chunk(label, block):
        return (struct.pack(">I", len(block)) + label + block
                + struct.pack(">I", zlib.crc32(label + block)))
    header = struct.pack(">2I5B", width, height, 8, 2, 0, 0, 0)
    stride = width * 3
    rows = b"".join(b"\0" + pixels[i:i+stride] for i in range(0, len(pixels), stride))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
            + chunk(b"IDAT", zlib.compress(rows, 2)) + chunk(b"IEND", b""))


def sheet(frames, columns=4):
    """One-based, stable numbering, even when individual downloads failed."""
    columns = max(1, min(columns, len(frames)))
    gap, W, H = 8, WIDTH + 8, HEIGHT + 8
    w, h = columns * W + gap, math.ceil(len(frames) / columns) * H + gap
    pixels = bytearray(b"\x11\x15\x1c" * (w*h))

    def fill(x, y, width, height, color):
        for offset in range(height):
            start = 3 * ((y + offset) * w + x)
            pixels[start:start + 3*width] = color * width

    for i, frame in enumerate(frames):
        x, y = i % columns * W + gap, i // columns * H + gap
        if frame:
            for row in range(HEIGHT):
                start, source = 3*((y+row)*w+x), 3*row*WIDTH
                pixels[start:start+3*WIDTH] = frame[source:source+3*WIDTH]
        else:
            fill(x, y, WIDTH, HEIGHT, b"\x2c\x31\x3b")
            fill(x+140, y+88, 40, 4, b"\x88\x94\xa3")
        number = f"{i+1:02}"
        fill(x+4, y+4, len(number)*12+7, 23, b"\x0a\x10\x1a")
        for j, digit in enumerate(number):
            for v, mask in enumerate(GLYPHS[int(digit)]):
                for u in range(3):
                    if int(mask) & (4 >> u):
                        fill(x+9+u*3+j*12, y+8+v*3, 3, 3, b"\x94\xf7\xcf")
    return png(w, h, pixels)


def download(row, stopped):
    """Get one bounded image into memory. Never fetch the wallpaper itself."""
    url = thumbnail_url(row["preview"])
    try:
        data = steam.request(url, image=True, limit=SIZE_LIMIT, timeout=14)
    except steam.Interrupted:
        if stopped.wait(0.6):
            raise steam.Problem("预览请求已停止。")
        data = steam.request(url, image=True, limit=SIZE_LIMIT, timeout=14)
        row["preview_retried"] = True
    fmt, ext = image_format(data)
    return data, fmt, ext


def fetch(items, target, columns=4, *, frames_only_if_gif=False, cache=None):
    """Called only after a user requested previews. Never fetch wallpaper content."""
    target.mkdir(parents=True, exist_ok=True)
    thumbs = target / "thumbs"
    thumbs.mkdir(exist_ok=True)
    stopped = threading.Event()
    if not items:
        return {"loaded": 0, "failed": 0, "sheet": None}

    def one(row):
        if stopped.is_set():
            return None, None, "预览请求已停止。"
        try:
            sid = steam.item_id(row["id"])
            data, fmt, ext = download(row, stopped)
            frame = None
            if FFMPEG:
                frame = decode(data, fmt)
                if frames_only_if_gif and fmt == "gif":
                    try:
                        strip = decode(data, fmt, sample=True)
                        if len(strip) > 1:
                            panel = thumbs / (sid + "-frames.png")
                            panel.write_bytes(sheet(strip, 3))
                            row["frame_sheet"] = panel.relative_to(target).as_posix()
                            row["frame_count"] = len(strip)
                    except steam.Problem as exc:
                        row["frame_error"] = str(exc)
                ext, data = "png", png(WIDTH, HEIGHT, frame)
            path = thumbs / (sid + "." + ext)
            path.write_bytes(data)
            return frame, path.relative_to(target).as_posix(), None
        except steam.Restricted as exc:
            stopped.set()
            row["restricted"] = True
            return None, None, str(exc)
        except steam.Problem as exc:
            return None, None, str(exc)

    with ThreadPoolExecutor(max_workers=4) as pool:
        loaded = list(pool.map(one, items))
    frames, failed = [], 0
    for pos, (row, (frame, path, error)) in enumerate(zip(items, loaded), 1):
        frames.append(frame)
        if error:
            row["preview_error"] = error
            failed += 1
        else:
            row["thumbnail"] = path
        if cache is not None:
            cache[row["id"]] = frame
    if cache is not None:
        return dict(loaded=len(items)-failed, failed=failed, sheet=None)
    visual.annotate(items, {r["id"]: visual.signature(img) for r, img in zip(items, frames)})
    name = None
    if any(frames):
        name = "sheet.png"
        (target / name).write_bytes(sheet(frames, columns))
    return dict(loaded=len(items)-failed, failed=failed, sheet=name)
