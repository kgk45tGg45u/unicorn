"""Draw the app icons: Unicorn's sign, a green disc with one orange quarter (an hour, and a part of it for everyone).

Standard library only (no image package). Run once: `python scripts/make_icons.py`.
Phones may cut the outer fifth of a maskable icon, so the sign stays in the middle 60 % there, on cream paper.
"""

import math
import struct
import zlib
from pathlib import Path

CREAM = (0xFF, 0xF7, 0xE6)
GREEN = (0x2F, 0x7A, 0x4D)
ORANGE = (0xF2, 0x91, 0x3D)
FINE = 3  # each point is drawn as 3 x 3 smaller ones, for a smooth edge


def colour_at(x, y, radius, ground):
    """The colour at a distance (x, y) from the middle; `ground` lies around the disc (None: nothing)."""
    far = math.hypot(x, y)
    if far > radius:
        return ground
    if far < radius * 0.2:
        return CREAM
    return ORANGE if x > 0 and y < 0 else GREEN


def draw(size, share, ground):
    """`share`: how much of the width the disc fills."""
    rows, middle, radius = [], size / 2, size * share / 2
    for py in range(size):
        row = bytearray([0])
        for px in range(size):
            total, seen = [0, 0, 0], 0
            for i in range(FINE * FINE):
                x = px + (i % FINE + 0.5) / FINE - middle
                y = py + (i // FINE + 0.5) / FINE - middle
                colour = colour_at(x, y, radius, ground)
                if colour is not None:
                    seen += 1
                    total = [a + b for a, b in zip(total, colour, strict=True)]
            row.extend(round(c / seen) if seen else 0 for c in total)
            row.append(round(255 * seen / (FINE * FINE)))
        rows.append(bytes(row))
    return b"".join(rows)


def png(size, share, ground=None):
    def chunk(kind, data):
        body = kind + data
        return struct.pack(">I", len(data)) + body + struct.pack(">I", zlib.crc32(body))

    header = struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    pixels = zlib.compress(draw(size, share, ground), 9)
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header) + chunk(b"IDAT", pixels) + chunk(b"IEND", b"")


if __name__ == "__main__":
    folder = Path(__file__).resolve().parent.parent / "static" / "icons"
    for size in (192, 512):
        (folder / f"icon-{size}.png").write_bytes(png(size, 0.94))
        (folder / f"icon-maskable-{size}.png").write_bytes(png(size, 0.58, CREAM))
