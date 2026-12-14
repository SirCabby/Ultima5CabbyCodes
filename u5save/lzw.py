"""The LZW packing of Ultima V's pictures (TILES.16 and the other *.16 / *.4 files).

A file starts with the unpacked size (4 bytes, little-endian); then come codes of 9 to 12 bits, the
lowest bit first. Codes below 0x100 are bytes, 0x100 starts the dictionary afresh and 0x101 ends the
data; each other code adds the previous string plus the first byte of the next to the dictionary,
and the codes grow a bit wider whenever the dictionary fills their width.
"""

from __future__ import annotations

import struct

CLEAR, END, FIRST = 0x100, 0x101, 0x102
MAX_BITS = 12


def unpack(data: bytes) -> bytes:
    """The unpacked bytes of an LZW file; ValueError if it is not one."""
    if len(data) < 4:
        raise ValueError("too short to be packed")
    size = struct.unpack_from("<I", data, 0)[0]
    src = data[4:]
    nbits = len(src) * 8
    out = bytearray()
    table: dict[int, bytes] = {}
    next_code, width, pos = FIRST, 9, 0
    prev: bytes = b""
    while pos + width <= nbits:
        i = pos >> 3
        word = int.from_bytes(src[i:i + 3].ljust(3, b"\0"), "little")
        code = (word >> (pos & 7)) & ((1 << width) - 1)
        pos += width
        if code == CLEAR:
            table.clear()
            next_code, width, prev = FIRST, 9, b""
            continue
        if code == END:
            break
        if not prev:
            if code > 0xFF:
                raise ValueError(f"code {code:#x} before any byte")
            prev = bytes([code])
            out += prev
            continue
        if code < 0x100:
            entry = bytes([code])
        elif code in table:
            entry = table[code]
        elif code == next_code:
            entry = prev + prev[:1]
        else:
            raise ValueError(f"unknown code {code:#x}")
        out += entry
        if next_code < (1 << MAX_BITS):
            table[next_code] = prev + entry[:1]
            next_code += 1
            if next_code >= (1 << width) and width < MAX_BITS:
                width += 1
        prev = entry
        if len(out) >= size:
            break
    if len(out) < size:
        raise ValueError(f"unpacked {len(out)} bytes of {size}")
    return bytes(out[:size])
