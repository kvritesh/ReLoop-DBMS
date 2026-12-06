"""Generate the ReLoop brand assets from one geometry.

The mark is a "loop-box": an isometric equipment crate whose outline is drawn as
one continuous loop ending in an arrow - a resource that keeps circulating.
The light top face keeps it readable as a box even at 16x16.

Outputs (static/img/brand/):
  reloop-icon.svg            app icon / favicon: mark on a rounded forest-green tile
  reloop-icon-square.svg     full-bleed tile for apple-touch / maskable icons
  reloop-mark.svg            mark only, transparent, for light backgrounds
  reloop-mark-light.svg      mark only, transparent, for dark backgrounds
  reloop-wordmark.svg        icon + "ReLoop" + tagline, for light backgrounds
  reloop-wordmark-dark.svg   icon + "ReLoop" + tagline, for dark backgrounds
  favicon-32.png, apple-touch-icon.png (180), icon-192.png, icon-512.png,
  icon-maskable-512.png, favicon.ico (16/32/48)   - rendered with headless Edge

    .\\.venv\\Scripts\\python.exe scripts\\make_brand_assets.py
"""
from __future__ import annotations

import struct
import subprocess
import tempfile
import zlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "static" / "img" / "brand"
EDGE = Path(r"C:\Program Files (x86)\Microsoft\Edge\Application\msedge.exe")
PROFILE = Path(tempfile.gettempdir()) / "reloop_edge_profile"

FOREST = "#0F4A36"        # tile
EMERALD = "#3DDC97"       # loop on the tile / on dark backgrounds
EMERALD_DEEP = "#11895C"  # loop on light backgrounds
MINT = "#D3F8E6"          # light accent: crate top face
INK_DARK = "#13201A"
INK_LIGHT = "#EEF3F0"

# isometric hexagon (pointy top) on a 64 grid
CX, CY, R = 32.0, 33.0, 19.5
DX, DY = R * 0.8660254, R / 2
T, UR, LR = (CX, CY - R), (CX + DX, CY - DY), (CX + DX, CY + DY)
B, LL, UL = (CX, CY + R), (CX - DX, CY + DY), (CX - DX, CY - DY)
C = (CX, CY)

PNG_SIGNATURE = bytes([137, 80, 78, 71, 13, 10, 26, 10])


def p(pt):
    return f"{pt[0]:.2f},{pt[1]:.2f}"


def mark(loop: str, face: str, width: float = 5.5) -> str:
    gap_top, gap_bottom = UR[1] + 4.6, LR[1] - 4.4      # opening on the right edge
    tip = (UR[0], gap_top + 7.0)
    face_d = f"M{p(T)} L{p(UR)} L{p(C)} L{p(UL)} Z"
    loop_d = (f"M{UR[0]:.2f},{gap_bottom:.2f} L{p(LR)} L{p(B)} L{p(LL)} L{p(UL)} L{p(T)} L{p(UR)} "
              f"L{UR[0]:.2f},{gap_top:.2f}")
    arrow_d = (f"M{UR[0] - 5.6:.2f},{gap_top - 0.2:.2f} L{UR[0] + 5.6:.2f},{gap_top - 0.2:.2f} "
               f"L{p(tip)} Z")
    # inner edge first so the light top face hides its rounded cap
    return (f'<path d="M{p(C)} L{p(B)}" stroke="{loop}" stroke-width="{width}" stroke-linecap="round"/>'
            f'<path d="{face_d}" fill="{face}"/>'
            f'<path d="{loop_d}" fill="none" stroke="{loop}" stroke-width="{width}" '
            f'stroke-linejoin="round" stroke-linecap="round"/>'
            f'<path d="{arrow_d}" fill="{loop}" stroke="{loop}" stroke-width="1.6" stroke-linejoin="round"/>')


def svg(body: str, w=64, h=64, title="ReLoop") -> str:
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {w} {h}" width="{w}" height="{h}" '
            f'role="img" aria-label="{title}"><title>{title}</title>{body}</svg>\n')


def icon(rx=15) -> str:
    return svg(f'<rect width="64" height="64" rx="{rx}" fill="{FOREST}"/>' + mark(EMERALD, MINT))


def wordmark(text_color: str, tag_color: str, loop_color: str) -> str:
    font = "Segoe UI, Inter, Helvetica, Arial, sans-serif"
    body = (f'<g><rect width="64" height="64" rx="15" fill="{FOREST}"/>{mark(EMERALD, MINT)}</g>'
            f'<text x="80" y="36" font-family="{font}" font-size="30" font-weight="700" letter-spacing="-0.5" '
            f'fill="{text_color}">Re<tspan fill="{loop_color}">Loop</tspan></text>'
            f'<text x="81" y="56" font-family="{font}" font-size="12.5" fill="{tag_color}" '
            f'letter-spacing="0.2">Event resource circulation</text>')
    return svg(body, w=270, h=64, title="ReLoop - Event resource circulation")


def write_svgs():
    OUT.mkdir(parents=True, exist_ok=True)
    files = {
        "reloop-icon.svg": icon(),
        "reloop-icon-square.svg": icon(rx=0),
        "reloop-mark.svg": svg(mark(EMERALD_DEEP, "#BDEFD7")),
        "reloop-mark-light.svg": svg(mark(EMERALD, MINT)),
        "reloop-wordmark.svg": wordmark(INK_DARK, "#5F6B65", EMERALD_DEEP),
        "reloop-wordmark-dark.svg": wordmark(INK_LIGHT, "#8A968F", EMERALD),
    }
    for name, content in files.items():
        (OUT / name).write_text(content, encoding="utf-8")
        print("wrote", name)


# ---- tiny PNG reader / writer (no third-party dependency) -----------------
def png_read(path: Path):
    """Decode an 8-bit RGB/RGBA PNG (what Edge screenshots produce) into RGBA rows."""
    data = path.read_bytes()
    pos, idat, width, height, bpp = 8, b"", 0, 0, 4
    while pos < len(data):
        length, ctype = struct.unpack(">I4s", data[pos:pos + 8])
        chunk = data[pos + 8:pos + 8 + length]
        if ctype == b"IHDR":
            width, height, depth, color = struct.unpack(">IIBB", chunk[:10])
            if depth != 8 or color not in (2, 6):
                raise ValueError(f"unsupported PNG format depth={depth} color={color}")
            bpp = 4 if color == 6 else 3
        elif ctype == b"IDAT":
            idat += chunk
        pos += 12 + length
    raw = zlib.decompress(idat)
    stride = width * bpp
    rows, prev, i = [], bytearray(stride), 0
    for _ in range(height):
        ftype, line = raw[i], bytearray(raw[i + 1:i + 1 + stride])
        i += 1 + stride
        for x in range(stride):
            a = line[x - bpp] if x >= bpp else 0
            b = prev[x]
            c = prev[x - bpp] if x >= bpp else 0
            if ftype == 1:
                line[x] = (line[x] + a) & 255
            elif ftype == 2:
                line[x] = (line[x] + b) & 255
            elif ftype == 3:
                line[x] = (line[x] + ((a + b) >> 1)) & 255
            elif ftype == 4:
                pa, pb, pc = abs(b - c), abs(a - c), abs(a + b - 2 * c)
                pred = a if pa <= pb and pa <= pc else (b if pb <= pc else c)
                line[x] = (line[x] + pred) & 255
        prev = line
        if bpp == 3:
            rgba = bytearray()
            for k in range(0, stride, 3):
                rgba += line[k:k + 3] + bytes([255])
            rows.append(rgba)
        else:
            rows.append(line)
    return width, height, rows


def png_write(path: Path, rows):
    h, w = len(rows), len(rows[0]) // 4

    def chunk(tag, payload):
        crc = zlib.crc32(tag + payload) & 0xFFFFFFFF
        return struct.pack(">I", len(payload)) + tag + payload + struct.pack(">I", crc)
    raw = b"".join(bytes([0]) + bytes(r) for r in rows)
    path.write_bytes(PNG_SIGNATURE + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 6, 0, 0, 0))
                     + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def rasterise_sheet(jobs):
    """Render several (svg, size, out) icons side by side on one transparent canvas
    with headless Edge, then crop each icon out of the screenshot."""
    if not EDGE.exists():
        print("Edge not found - PNG icons skipped")
        return
    tallest = max(size for _, size, _ in jobs)
    canvas_w = max(600, sum(size for _, size, _ in jobs) + 10 * len(jobs))
    x, placed, parts = 0, [], []
    for svg_name, size, out_name in jobs:
        src = (OUT / svg_name).read_text(encoding="utf-8").replace(
            "<svg ", f'<svg style="position:absolute;left:{x}px;top:0;width:{size}px;height:{size}px" ', 1)
        parts.append(src)
        placed.append((x, size, out_name))
        x += size + 10
    PROFILE.mkdir(exist_ok=True)
    page = PROFILE / "sheet.html"
    page.write_text("<!doctype html><html><head><style>html,body{margin:0;background:transparent}</style>"
                    f"</head><body>{''.join(parts)}</body></html>", encoding="utf-8")
    shot = PROFILE / "sheet.png"
    shot.unlink(missing_ok=True)
    subprocess.run([str(EDGE), "--headless=new", "--disable-gpu", "--hide-scrollbars", "--no-first-run",
                    f"--user-data-dir={PROFILE / 'profile'}", "--default-background-color=00000000",
                    "--force-device-scale-factor=1", f"--window-size={canvas_w},{max(tallest, 200)}",
                    f"--screenshot={shot}", page.as_uri()], capture_output=True, timeout=90)
    _, _, rows = png_read(shot)
    for x0, size, out_name in placed:
        png_write(OUT / out_name, [r[x0 * 4:(x0 + size) * 4] for r in rows[:size]])
        print("wrote", out_name)


def write_ico(pngs):
    """favicon.ico holding PNG-compressed images (supported by all current browsers)."""
    images = [(size, (OUT / name).read_bytes()) for size, name in pngs if (OUT / name).exists()]
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, blobs = b"", b""
    for size, data in images:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(data), offset)
        blobs += data
        offset += len(data)
    (OUT / "favicon.ico").write_bytes(header + entries + blobs)
    print("wrote favicon.ico", [s for s, _ in images])


def main():
    write_svgs()
    rasterise_sheet([("reloop-icon.svg", 16, "favicon-16.png"), ("reloop-icon.svg", 32, "favicon-32.png"),
                     ("reloop-icon.svg", 48, "favicon-48.png"), ("reloop-icon-square.svg", 180, "apple-touch-icon.png"),
                     ("reloop-icon.svg", 192, "icon-192.png")])
    rasterise_sheet([("reloop-icon.svg", 512, "icon-512.png")])
    rasterise_sheet([("reloop-icon-square.svg", 512, "icon-maskable-512.png")])
    write_ico([(16, "favicon-16.png"), (32, "favicon-32.png"), (48, "favicon-48.png")])
    for tmp in ("favicon-16.png", "favicon-48.png"):
        (OUT / tmp).unlink(missing_ok=True)


if __name__ == "__main__":
    main()
