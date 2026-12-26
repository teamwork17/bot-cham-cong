"""Tạo icon.ico cho WorkSession (cùng kiểu logo với dashboard: ô xanh bo góc + đồng hồ trắng).

Chạy: python make_icon.py   -> ghi ra icon.ico cạnh file này. Chỉ dùng thư viện chuẩn.
"""

import math
import os
import struct
import zlib

BLUE = (0x25, 0x7D, 0xE0)
WHITE = (0xFF, 0xFF, 0xFF)


def _seg_dist(px, py, ax, ay, bx, by):
    dx, dy = bx - ax, by - ay
    t = max(0.0, min(1.0, ((px - ax) * dx + (py - ay) * dy) / (dx * dx + dy * dy)))
    return math.hypot(px - (ax + t * dx), py - (ay + t * dy))


def _sample(u, v):
    """Màu tại điểm (u, v) trong [0,1]: 0 = trong suốt, 1 = nền xanh, 2 = nét trắng."""
    r = 0.23
    cx = min(max(u, r), 1 - r)
    cy = min(max(v, r), 1 - r)
    if (u - cx) ** 2 + (v - cy) ** 2 > r * r:
        return 0
    d = math.hypot(u - 0.5, v - 0.5)
    w = 0.052
    if abs(d - 0.29) <= w:  # vành đồng hồ
        return 2
    if _seg_dist(u, v, 0.5, 0.5, 0.5, 0.30) <= w * 0.95:  # kim phút
        return 2
    if _seg_dist(u, v, 0.5, 0.5, 0.635, 0.585) <= w * 0.95:  # kim giờ
        return 2
    return 1


def render(n, ss=4):
    """Trả về list các hàng, mỗi hàng là bytes RGBA (khử răng cưa bằng supersampling)."""
    rows = []
    for y in range(n):
        row = bytearray()
        for x in range(n):
            acc = [0, 0, 0, 0]
            for j in range(ss):
                for i in range(ss):
                    k = _sample((x + (i + 0.5) / ss) / n, (y + (j + 0.5) / ss) / n)
                    if k:
                        c = BLUE if k == 1 else WHITE
                        acc[0] += c[0]; acc[1] += c[1]; acc[2] += c[2]; acc[3] += 1
            a = acc[3]
            if a:
                row += bytes((acc[0] // a, acc[1] // a, acc[2] // a, round(255 * a / (ss * ss))))
            else:
                row += b"\0\0\0\0"
        rows.append(bytes(row))
    return rows


def png_bytes(n, rows):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)

    raw = b"".join(b"\0" + r for r in rows)
    return (b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", struct.pack(">IIBBBBB", n, n, 8, 6, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(raw, 9)) + chunk(b"IEND", b""))


def dib_bytes(n, rows):
    """Ảnh BMP 32-bit (BGRA, từ dưới lên) + mặt nạ AND rỗng: định dạng icon tương thích nhất."""
    header = struct.pack("<IiiHHIIiiII", 40, n, n * 2, 1, 32, 0, 0, 0, 0, 0, 0)
    pixels = b""
    for r in reversed(rows):
        pixels += b"".join(bytes((r[i + 2], r[i + 1], r[i], r[i + 3])) for i in range(0, len(r), 4))
    mask_row = ((n + 31) // 32) * 4
    return header + pixels + b"\0" * (mask_row * n)


def write_ico(path, sizes=(16, 24, 32, 48, 64, 128, 256)):
    images = []
    for n in sizes:
        rows = render(n, ss=6 if n <= 32 else 4)
        images.append(png_bytes(n, rows) if n >= 256 else dib_bytes(n, rows))
    header = struct.pack("<HHH", 0, 1, len(images))
    offset = 6 + 16 * len(images)
    entries, data = b"", b""
    for n, img in zip(sizes, images):
        entries += struct.pack("<BBBBHHII", n % 256, n % 256, 0, 0, 1, 32, len(img), offset + len(data))
        data += img
    with open(path, "wb") as f:
        f.write(header + entries + data)


if __name__ == "__main__":
    out = os.path.join(os.path.dirname(os.path.abspath(__file__)), "icon.ico")
    write_ico(out)
    print("Đã tạo", out)
