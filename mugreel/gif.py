"""A small animated GIF writer. Each frame stores only the part that changed,
with its own palette, so colours are exact unless one change needs over 255."""
import struct


def _lzw(codes, bits):
    """GIF's variable-width LZW."""
    clear, end = 1 << bits, (1 << bits) + 1
    out = bytearray()
    size, limit = bits + 1, 1 << (bits + 1)
    table, free = {}, end + 1
    hold, held = clear, size
    prefix = codes[0]
    for c in codes[1:]:
        key = prefix << 8 | c
        code = table.get(key)
        if code is not None:
            prefix = code
            continue
        hold |= prefix << held
        held += size
        while held >= 8:
            out.append(hold & 255)
            hold >>= 8
            held -= 8
        if free < 4096:
            table[key] = free
            if free == limit:
                size += 1
                limit <<= 1
            free += 1
        else:
            hold |= clear << held
            held += size
            size, limit = bits + 1, 1 << (bits + 1)
            table, free = {}, end + 1
        prefix = c
    hold |= prefix << held
    held += size
    # The decoder has added one more entry by now; its code size may have grown.
    if free == limit and size < 12:
        size += 1
    hold |= end << held
    held += size
    while held > 0:
        out.append(hold & 255)
        hold >>= 8
        held -= 8
    return bytes(out)


def _fewer(colours):
    """{colour: colour} merging close colours until 255 are left."""
    for drop in range(1, 8):
        merged = {c: c >> drop & (0x010101 * (255 >> drop)) for c in colours}
        if len(set(merged.values())) <= 255:
            groups = {}
            for c, k in merged.items():
                groups.setdefault(k, []).append(c)
            return {c: groups[k][0] for c, k in merged.items()}


class Writer:
    """with Writer(path, w, h, fps) as gif: gif.add(pixels), ... pixels: w*h 0xRRGGBB."""

    def __init__(self, path, width, height, fps):
        self.w, self.h, self.delay = width, height, 100 // fps
        self.fh = open(path, "wb")
        self.fh.write(b"GIF89a" + struct.pack("<HHBBB", width, height, 0x70, 0, 0))
        self.fh.write(b"\x21\xFF\x0BNETSCAPE2.0\x03\x01\x00\x00\x00")       # loop for ever
        self.shown = self.waiting = None                                  # the last frame, and its bytes
        self.wait = 0

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self._flush()
        self.fh.write(b";")
        self.fh.close()

    def add(self, pixels, count=1):
        """The next frame, shown for `count` frames."""
        box = self._changed(pixels)
        if box is not None or self.waiting is None:
            self._flush()
            self.waiting, self.wait = self._image(pixels, box or (0, 0, 1, 1)), 0
            self.shown = pixels
        self.wait += count * self.delay

    def _changed(self, new):
        """The box (x0, y0, x1, y1) around what differs from the last frame, or None."""
        old, w = self.shown, self.w
        if old is None:
            return 0, 0, w, self.h
        if old == new:
            return None
        rows = [y for y in range(self.h) if old[y * w:y * w + w] != new[y * w:y * w + w]]
        x0, x1 = w, 0
        for y in rows:
            a, b = old[y * w:y * w + w], new[y * w:y * w + w]
            for x in range(x0):
                if a[x] != b[x]:
                    x0 = x
                    break
            for x in range(w - 1, x1 - 1, -1):
                if a[x] != b[x]:
                    x1 = x + 1
                    break
        return x0, rows[0], x1, rows[-1] + 1

    def _image(self, new, box):
        x0, y0, x1, y1 = box
        old, w = self.shown, self.w
        part = []
        for y in range(y0, y1):
            row = new[y * w + x0:y * w + x1]
            if old is None:
                part += row
            else:                                    # None: see-through, the last frame shows
                part += [None if a == b else a for a, b in zip(row, old[y * w + x0:y * w + x1])]
        colours = set(part)
        colours.discard(None)
        if len(colours) > 255:
            same = _fewer(colours)
            part = [same.get(c) for c in part]
            colours = set(same.values())
        table = sorted(colours)
        clear = len(table)                           # the see-through index
        bits = max(2, clear.bit_length())
        index = {c: i for i, c in enumerate(table)}
        index[None] = clear
        data = _lzw(bytes(map(index.__getitem__, part)), bits)
        palette = b"".join(c.to_bytes(3, "big") for c in table).ljust(3 << bits, b"\0")
        head = struct.pack("<BHHHHB", 0x2C, x0, y0, x1 - x0, y1 - y0, 0x80 | bits - 1)
        blocks = b"".join(bytes([len(data[i:i + 255])]) + data[i:i + 255] for i in range(0, len(data), 255))
        return clear, head + palette + bytes([bits]) + blocks + b"\0"

    def _flush(self):
        if self.waiting is None:
            return
        clear, image = self.waiting
        delay = min(self.wait, 65535)
        self.fh.write(b"\x21\xF9\x04" + struct.pack("<BHB", 0x05, delay, clear) + b"\0" + image)
        self.waiting = None
