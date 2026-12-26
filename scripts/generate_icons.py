#!/usr/bin/env python3
"""Generate high-resolution Insomniac application icons for Windows, macOS, and Linux.

Creates:
- insomniac/assets/insomniac.png        (1024x1024 rounded squircle master)
- insomniac/assets/insomniac.ico        (Windows multi-res ICO: 16..256)
- insomniac/assets/insomniac.icns       (macOS HIG-padded multi-res ICNS: 16..1024)
- insomniac/assets/icons/insomniac-{16,24,32,48,64,128,256,512}.png (Linux hicolor PNGs)

Works using PyCairo + GdkPixbuf (system Linux) or Pillow (optional).
"""

from __future__ import annotations

import argparse
import io
import math
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
ASSETS_DIR = ROOT / "insomniac" / "assets"
HICOLOR_ICONS_DIR = ASSETS_DIR / "icons"

LINUX_PNG_SIZES = (16, 24, 32, 48, 64, 128, 256, 512)
WINDOWS_ICO_SIZES = (16, 24, 32, 48, 64, 128, 256)
MACOS_ICNS_CHUNKS = (
    (b"icp4", 16),
    (b"icp5", 32),
    (b"icp6", 64),
    (b"ic07", 128),
    (b"ic08", 256),
    (b"ic09", 512),
    (b"ic10", 1024),
    (b"ic11", 32),
    (b"ic12", 64),
    (b"ic13", 256),
    (b"ic14", 512),
)


def _squircle_path(ctx, x: float, y: float, size: float, exponent: float = 4.6, steps: int = 360) -> None:
    """Traces a smooth macOS-style superellipse (squircle) path on a Cairo context."""
    half = size / 2.0
    cx = x + half
    cy = y + half
    inv_exp = 2.0 / exponent
    for i in range(steps):
        theta = (2.0 * math.pi * i) / steps
        cos_t = math.cos(theta)
        sin_t = math.sin(theta)
        px = cx + math.copysign(abs(cos_t) ** inv_exp, cos_t) * half
        py = cy + math.copysign(abs(sin_t) ** inv_exp, sin_t) * half
        if i == 0:
            ctx.move_to(px, py)
        else:
            ctx.line_to(px, py)
    ctx.close_path()


def _load_cairo_surface(source_path: Path):
    import cairo
    import gi

    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf

    pb = GdkPixbuf.Pixbuf.new_from_file(str(source_path))
    if not pb.get_has_alpha():
        pb = pb.add_alpha(False, 0, 0, 0)
    w, h = pb.get_width(), pb.get_height()
    stride = pb.get_rowstride()
    pixels = pb.get_pixels()

    surface = cairo.ImageSurface(cairo.FORMAT_ARGB32, w, h)
    buf = surface.get_data()
    dst_stride = surface.get_stride()

    # Convert RGBA (GdkPixbuf) -> premultiplied BGRA (Cairo ARGB32 on little-endian)
    for row in range(h):
        src_off = row * stride
        dst_off = row * dst_stride
        src_row = pixels[src_off : src_off + w * 4]
        out = bytearray(w * 4)
        for col in range(0, w * 4, 4):
            r = src_row[col]
            g = src_row[col + 1]
            b = src_row[col + 2]
            a = src_row[col + 3]
            if a == 255:
                out[col] = b
                out[col + 1] = g
                out[col + 2] = r
                out[col + 3] = 255
            elif a > 0:
                out[col] = (b * a + 127) // 255
                out[col + 1] = (g * a + 127) // 255
                out[col + 2] = (r * a + 127) // 255
                out[col + 3] = a
        buf[dst_off : dst_off + w * 4] = out
    surface.mark_dirty()
    return surface


def _render_squircle_icon(
    src_surface,
    canvas_size: int = 1024,
    *,
    margin_ratio: float = 0.03,
    add_shadow: bool = False,
):
    import cairo

    out = cairo.ImageSurface(cairo.FORMAT_ARGB32, canvas_size, canvas_size)
    ctx = cairo.Context(out)
    ctx.set_antialias(cairo.ANTIALIAS_BEST)

    margin = canvas_size * margin_ratio
    box_size = canvas_size - 2.0 * margin

    # Optional subtle soft drop shadow (for macOS HIG Dock icons)
    if add_shadow:
        shadow_layers = [
            (0.022, 0.012, 0.14),
            (0.015, 0.008, 0.16),
            (0.009, 0.004, 0.14),
        ]
        for y_off_r, spread_r, alpha in shadow_layers:
            spread = canvas_size * spread_r
            y_off = canvas_size * y_off_r
            ctx.save()
            _squircle_path(
                ctx,
                margin - spread,
                margin - spread + y_off,
                box_size + 2.0 * spread,
            )
            ctx.set_source_rgba(0.0, 0.0, 0.0, alpha)
            ctx.fill()
            ctx.restore()

    # Clip to squircle and draw source artwork scaled smoothly into the squircle
    ctx.save()
    _squircle_path(ctx, margin, margin, box_size)
    ctx.clip()

    src_w = src_surface.get_width()
    src_h = src_surface.get_height()
    scale = box_size / float(min(src_w, src_h))
    ctx.translate(margin, margin)
    ctx.scale(scale, scale)

    pattern = cairo.SurfacePattern(src_surface)
    pattern.set_filter(cairo.FILTER_BEST)
    ctx.set_source(pattern)
    ctx.paint()
    ctx.restore()

    # Crisp subtle warm inner specular rim for modern desktop polish
    ctx.save()
    inset = max(1.0, canvas_size * 0.0025)
    _squircle_path(ctx, margin + inset, margin + inset, box_size - 2.0 * inset)
    rim_grad = cairo.LinearGradient(0, margin, 0, margin + box_size)
    rim_grad.add_color_stop_rgba(0.0, 1.0, 0.92, 0.80, 0.24)
    rim_grad.add_color_stop_rgba(0.5, 1.0, 0.88, 0.72, 0.06)
    rim_grad.add_color_stop_rgba(1.0, 0.0, 0.0, 0.0, 0.22)
    ctx.set_source(rim_grad)
    ctx.set_line_width(max(1.5, canvas_size * 0.003))
    ctx.stroke()
    ctx.restore()

    return out


def _surface_to_png_bytes(surface) -> bytes:
    buf = io.BytesIO()
    surface.write_to_png(buf)
    return buf.getvalue()


def _resize_png_bytes(png_bytes: bytes, size: int) -> tuple[bytes, bytes]:
    """High-quality Lanczos downscale via GdkPixbuf, returning (png_bytes, raw_rgba_bytes)."""
    import gi

    gi.require_version("GdkPixbuf", "2.0")
    from gi.repository import GdkPixbuf

    loader = GdkPixbuf.PixbufLoader.new_with_type("png")
    loader.write(png_bytes)
    loader.close()
    pb = loader.get_pixbuf()
    if pb.get_width() != size or pb.get_height() != size:
        pb = pb.scale_simple(size, size, GdkPixbuf.InterpType.HYPER)

    ok, out_png = pb.save_to_bufferv("png", [], [])
    if not ok:
        raise RuntimeError(f"Failed to encode {size}x{size} PNG")

    # Extract tightly packed RGBA bytes
    stride = pb.get_rowstride()
    raw = pb.get_pixels()
    if stride == size * 4:
        rgba = bytes(raw)
    else:
        chunks = [raw[row * stride : row * stride + size * 4] for row in range(size)]
        rgba = b"".join(chunks)

    return bytes(out_png), rgba


def _rgba_to_ico_dib(rgba: bytes, size: int) -> bytes:
    """Encodes an RGBA image as a 32-bit BGRA Windows ICO DIB (BITMAPINFOHEADER + XOR + AND mask)."""
    # BITMAPINFOHEADER (40 bytes): height is 2*size (XOR + AND masks)
    header = struct.pack(
        "<IiiHHIIiiII",
        40,            # biSize
        size,          # biWidth
        size * 2,      # biHeight (XOR + AND)
        1,             # biPlanes
        32,            # biBitCount
        0,             # biCompression (BI_RGB)
        size * size * 4,
        0,
        0,
        0,
        0,
    )

    # Bottom-up BGRA XOR mask
    xor_rows = bytearray()
    for y in range(size - 1, -1, -1):
        row_start = y * size * 4
        for x in range(size):
            off = row_start + x * 4
            r = rgba[off]
            g = rgba[off + 1]
            b = rgba[off + 2]
            a = rgba[off + 3]
            xor_rows.extend((b, g, r, a))

    # Bottom-up 1-bit AND transparency mask padded to 4-byte row boundary
    and_row_bytes = ((size + 31) // 32) * 4
    and_mask = bytearray()
    for y in range(size - 1, -1, -1):
        row_buf = bytearray(and_row_bytes)
        row_start = y * size * 4
        for x in range(size):
            a = rgba[row_start + x * 4 + 3]
            if a == 0:
                row_buf[x // 8] |= 1 << (7 - (x % 8))
        and_mask.extend(row_buf)

    return header + bytes(xor_rows) + bytes(and_mask)


def build_ico(master_png: bytes, output_path: Path) -> None:
    """Builds a multi-resolution Windows .ico (DIB for <=128, PNG for 256)."""
    entries: list[tuple[int, bytes]] = []
    for sz in WINDOWS_ICO_SIZES:
        png_data, rgba = _resize_png_bytes(master_png, sz)
        payload = png_data if sz >= 256 else _rgba_to_ico_dib(rgba, sz)
        entries.append((sz, payload))

    count = len(entries)
    header = struct.pack("<HHH", 0, 1, count)
    offset = 6 + 16 * count
    dir_entries = bytearray()
    payloads = bytearray()

    for sz, data in entries:
        dim = 0 if sz >= 256 else sz
        dir_entries.extend(
            struct.pack("<BBBBHHII", dim, dim, 0, 0, 1, 32, len(data), offset)
        )
        payloads.extend(data)
        offset += len(data)

    output_path.write_bytes(header + bytes(dir_entries) + bytes(payloads))


def build_icns(macos_master_png: bytes, output_path: Path) -> None:
    """Builds a multi-resolution macOS .icns file (16px up to 1024px Retina)."""
    cache: dict[int, bytes] = {}
    body = bytearray()
    for chunk_type, sz in MACOS_ICNS_CHUNKS:
        if sz not in cache:
            cache[sz] = macos_master_png if sz == 1024 else _resize_png_bytes(macos_master_png, sz)[0]
        data = cache[sz]
        body.extend(struct.pack(">4sI", chunk_type, len(data) + 8))
        body.extend(data)

    total_len = 8 + len(body)
    output_path.write_bytes(struct.pack(">4sI", b"icns", total_len) + bytes(body))


def generate_all(source_image: Path, *, output_dir: Path = ASSETS_DIR) -> None:
    output_dir.mkdir(parents=True, exist_ok=True)
    icons_dir = output_dir / "icons"
    icons_dir.mkdir(parents=True, exist_ok=True)

    src_surface = _load_cairo_surface(source_image)

    # 1. Master 1024x1024 rounded squircle PNG (Linux, Windows, Qt runtime)
    desktop_surface = _render_squircle_icon(
        src_surface, canvas_size=1024, margin_ratio=0.03, add_shadow=False
    )
    master_png = _surface_to_png_bytes(desktop_surface)
    (output_dir / "insomniac.png").write_bytes(master_png)

    # 2. Linux hicolor PNG sizes (16..512)
    for sz in LINUX_PNG_SIZES:
        png_data, _ = _resize_png_bytes(master_png, sz)
        (icons_dir / f"insomniac-{sz}.png").write_bytes(png_data)

    # 3. Windows .ico (16, 24, 32, 48, 64, 128, 256)
    build_ico(master_png, output_dir / "insomniac.ico")

    # 4. macOS .icns with Apple HIG ~9.7% transparent margin + soft drop shadow
    macos_surface = _render_squircle_icon(
        src_surface, canvas_size=1024, margin_ratio=0.097, add_shadow=True
    )
    macos_master_png = _surface_to_png_bytes(macos_surface)
    build_icns(macos_master_png, output_dir / "insomniac.icns")

    print(f"Generated icons in {output_dir}:")
    for p in [
        output_dir / "insomniac.png",
        output_dir / "insomniac.ico",
        output_dir / "insomniac.icns",
        *(icons_dir / f"insomniac-{sz}.png" for sz in LINUX_PNG_SIZES),
    ]:
        print(f"  {p.relative_to(ROOT)} ({p.stat().st_size:,} bytes)")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Generate high-res cross-platform icons for Insomniac.")
    parser.add_argument(
        "source",
        type=Path,
        help="Path to the 1024x1024 source artwork image (PNG or JPEG).",
    )
    parser.add_argument(
        "--output-dir",
        type=Path,
        default=ASSETS_DIR,
        help="Target assets directory (default: insomniac/assets).",
    )
    args = parser.parse_args(argv)
    if not args.source.is_file():
        print(f"Error: source image not found: {args.source}", file=sys.stderr)
        return 1
    generate_all(args.source, output_dir=args.output_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
