"""Draw Tonal Planner's icons as PNG and ICO with no libraries: the split lime/coral square on dark.

Run from the repo root: python3 scripts/make_icons.py src/tonalweb/static/icons
"""
import struct, sys, zlib
from pathlib import Path

DARK, LIME, CORAL = (0x0a, 0x0c, 0x0f), (0xc8, 0xf0, 0x31), (0xff, 0x6b, 0x4a)
SS = 4  # supersampling per axis


def inside_round(x, y, x0, y0, side, r):
    """Is (x, y) inside the square at (x0, y0) of this side with corner radius r?"""
    if not (x0 <= x < x0 + side and y0 <= y < y0 + side):
        return False
    cx = min(max(x, x0 + r), x0 + side - r)
    cy = min(max(y, y0 + r), y0 + side - r)
    return (x - cx) ** 2 + (y - cy) ** 2 <= r * r


def draw(size, bg_radius, inset, mark_radius):
    """RGBA rows. bg_radius 0 = full-bleed background (iOS rounds the corners itself)."""
    rows = []
    mark = size - 2 * inset
    for py in range(size):
        row = bytearray()
        for px in range(size):
            acc = [0.0, 0.0, 0.0, 0.0]
            for sy in range(SS):
                for sx in range(SS):
                    x, y = px + (sx + .5) / SS, py + (sy + .5) / SS
                    if not inside_round(x, y, 0, 0, size, bg_radius):
                        continue
                    colour = DARK
                    if inside_round(x, y, inset, inset, mark, mark_radius):
                        # The split runs from the mark's top-right corner to its bottom-left one.
                        colour = LIME if (x - inset) + (y - inset) < mark else CORAL
                    for i in range(3):
                        acc[i] += colour[i]
                    acc[3] += 255
            n = SS * SS
            alpha = acc[3] / n
            rgb = [round(acc[i] / (acc[3] / 255)) if acc[3] else 0 for i in range(3)]
            row += bytes(rgb + [round(alpha)])
        rows.append(bytes(row))
    return rows


def png(rows, size):
    raw = b"".join(b"\x00" + r for r in rows)
    chunk = lambda tag, data: struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def ico(pngs):
    """An ICO holding PNG images (every browser in use reads these)."""
    header = struct.pack("<HHH", 0, 1, len(pngs))
    offset = 6 + 16 * len(pngs)
    entries, data = b"", b""
    for size, blob in pngs:
        entries += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(blob), offset + len(data))
        data += blob
    return header + entries + data


out = Path(sys.argv[1])
out.mkdir(parents=True, exist_ok=True)
# Browser tab icon: like favicon.svg (32 units, rounded dark tile, 4-unit inset, square mark).
small = [(s, png(draw(s, s * 8 / 32, s * 4 / 32, 0), s)) for s in (16, 32, 48)]
(out / "favicon.ico").write_bytes(ico(small))
# iPhone home screen: full-bleed dark (iOS adds the rounded corners), a larger mark with softly rounded corners.
touch = png(draw(180, 0, 30, 26), 180)
(out / "apple-touch-icon.png").write_bytes(touch)
print(sorted((p.name, p.stat().st_size) for p in out.iterdir()))
