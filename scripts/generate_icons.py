"""Generate a simple terminal/transfer package icon using only the standard library."""
from pathlib import Path
import struct
import zlib


def icon(size):
    def pixel(x, y):
        x, y = x * 64 // size, y * 64 // size
        if 6 <= x < 58 and 10 <= y < 54:
            if y < 17:
                return (44, 68, 92, 255)
            if (18 <= x < 43 and 26 <= y < 30) or (40 <= x < 44 and 23 <= y < 33):
                return (71, 211, 172, 255)
            if (21 <= x < 46 and 38 <= y < 42) or (20 <= x < 24 and 35 <= y < 45):
                return (89, 171, 255, 255)
            return (20, 37, 55, 255)
        return (0, 0, 0, 0)

    def chunk(kind, data):
        return struct.pack('>I', len(data)) + kind + data + struct.pack('>I', zlib.crc32(kind + data) & 0xffffffff)

    rows = b''.join(b'\0' + bytes(v for x in range(size) for v in pixel(x, y)) for y in range(size))
    return (b'\x89PNG\r\n\x1a\n' + chunk(b'IHDR', struct.pack('>IIBBBBB', size, size, 8, 6, 0, 0, 0))
            + chunk(b'IDAT', zlib.compress(rows, 9)) + chunk(b'IEND', b''))


if __name__ == '__main__':
    directory = Path(__file__).resolve().parents[1] / 'packages/cli'
    for name, size in [('ICON.PNG', 64), ('ICON_256.PNG', 256)]:
        (directory / name).write_bytes(icon(size))
