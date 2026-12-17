"""Mug Sans, for captions."""
import json
import os

DATA = os.path.join(os.path.dirname(os.path.abspath(__file__)), "data")


class CaptionFont:
    """A proportional, kerned pixel font (a .mugfont.json file)."""

    def __init__(self, path=None):
        with open(path or os.path.join(DATA, "mug-sans.mugfont.json"), encoding="utf-8") as fh:
            d = json.load(fh)
        self.line_height, self.space, self.kern = d["lh"], d["sp"], d.get("k", {})
        self.glyphs = {}
        for ch, (advance, x0, y0, w, rows) in d["g"].items():
            ink = [(x0 + x, y0 + y) for y, bits in enumerate(rows) for x in range(w)
                   if bits >> (w - 1 - x) & 1]
            self.glyphs[ch] = (advance, ink)

    def ink(self, text):
        """The pixels one line of text lights, as [(x, y)]."""
        out, x = [], 0
        for i, ch in enumerate(text):
            advance, ink = self.glyphs.get(ch, (self.space, ()))
            out += [(x + dx, dy) for dx, dy in ink]
            x += advance + self.kern.get(text[i:i + 2], 0)
        return out

    def width(self, text):
        return max((x for x, _ in self.ink(text)), default=-1) + 1

    def wrap(self, text, width):
        """Lines of at most `width` pixels, broken at spaces (and at newlines)."""
        lines = []
        for part in text.split("\n"):
            line = ""
            for word in part.split(" "):
                longer = line + " " + word if line else word
                if line and self.width(longer) > width:
                    lines.append(line)
                    line = word
                else:
                    line = longer
            lines.append(line)
        return lines
