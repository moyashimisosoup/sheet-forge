"""The program icon, drawn in code so that window and executable share one source."""
BLUE, WHITE, SOFT = (31, 94, 158, 255), (255, 255, 255, 255), (159, 197, 232, 255)


def sample(u, v):
    """Colour at a point of the unit square: a small table whose last row is new."""
    dx, dy = max(abs(u - .5) - .30, 0), max(abs(v - .5) - .30, 0)
    if dx * dx + dy * dy > .19 ** 2:
        return (0, 0, 0, 0)
    if not (.22 <= u <= .78 and .22 <= v <= .78):
        return BLUE
    row, col = (v - .22) / .56 * 3, (u - .22) / .56 * 2
    if min(row % 1, 1 - row % 1) * .56 / 3 < .022 and .25 < v < .75 or min(col % 1, 1 - col % 1) * .28 < .022 and .25 < u < .75:
        return BLUE
    return SOFT if row >= 2 else WHITE


def pixels(size):
    """RGBA rows with 4x4 supersampling."""
    rows = []
    for y in range(size):
        line = []
        for x in range(size):
            spots = [sample((x + (i + .5) / 4) / size, (y + (j + .5) / 4) / size) for i in range(4) for j in range(4)]
            alpha = sum(s[3] for s in spots)
            line.append((*(round(sum(s[k] * s[3] for s in spots) / alpha) if alpha else 0 for k in range(3)), round(alpha / 16)))
        rows.append(line)
    return rows


def png(size):
    import struct
    import zlib

    def chunk(kind, data):
        return struct.pack(">I", len(data)) + kind + data + struct.pack(">I", zlib.crc32(kind + data))
    raw = b"".join(b"\0" + bytes(c for p in row for c in p) for row in pixels(size))
    return b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)) + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b"")


def ico(sizes=(16, 20, 24, 32, 48, 64, 256)):
    import struct
    images = [png(s) for s in sizes]
    head, offset = struct.pack("<HHH", 0, 1, len(images)), 6 + 16 * len(images)
    for size, image in zip(sizes, images):
        head += struct.pack("<BBBBHHII", size % 256, size % 256, 0, 0, 1, 32, len(image), offset)
        offset += len(image)
    return head + b"".join(images)
