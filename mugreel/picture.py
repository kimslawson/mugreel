"""What a frame of a reel looks like: round LEDs on a dark panel, the panel
tilting with the mug, and a caption underneath."""
import math
from array import array
from collections import OrderedDict
from operator import itemgetter

W, H = 32, 16
UNLIT = (0x17, 0x19, 0x1E)          # an LED that's off
PANEL = 0x0B0C0E                    # between and around the LEDs
INK = 0x9AA0AA                      # captions
MARGIN = 24                         # round the LEDs
TILT_MARGIN = 24                    # more of it, when the panel tilts
TURN = 0.4                          # degrees on screen per degree of tilt left/right
TIP = 1.4                           # ... and away from/toward you, in perspective
EYE = 2.0                           # viewing distance for that, in panel heights


def led(rgb):
    """The look of an LED lit in 0xRRGGBB: its light on top of the unlit grey, so
    a dim LED never looks darker than one that's off."""
    r, g, b = (u + ((rgb >> s & 255) * (255 - u) + 127) // 255 for u, s in zip(UNLIT, (16, 8, 0)))
    return r << 16 | g << 8 | b


def _mix(a, b, t):
    return sum(int((a >> s & 255) + ((b >> s & 255) - (a >> s & 255)) * t + 0.5) << s for s in (16, 8, 0))


class Picture:
    """Turns recorded frames into rows of 0xRRGGBB, `width` x `height` pixels.
    shades: steps of edge smoothing round each LED (1 = none)."""

    def __init__(self, font, led_px=14, tilting=False, captions=(), caption_scale=3, shades=1):
        self.font, self.led_px, self.scale, self.shades = font, led_px, caption_scale, shades
        pad = MARGIN + (TILT_MARGIN if tilting else 0)
        self.left, self.top = pad, pad
        self.panel_w, self.panel_h = W * led_px + 2 * pad, H * led_px + 2 * pad
        self.width = self.panel_w
        self.lines = {}
        rows = 0
        for text in set(captions):
            self.lines[text] = font.wrap(text, (self.width - 2 * MARGIN) // caption_scale) if text else []
            rows = max(rows, len(self.lines[text]))
        self.caption_h = rows * (font.line_height + 2) * caption_scale + 16 if rows else 0
        # Movies need even sizes.
        self.caption_h += (self.panel_h + self.caption_h) % 2
        self.height = self.panel_h + self.caption_h
        self._poses, self._strips = OrderedDict(), {}

    def frame(self, screen, caption="", pitch=0, roll=0):
        """The picture as a tuple of 0xRRGGBB; screen is 32 x 16 x RGB bytes."""
        colours = [PANEL]
        seen = {}
        for i in range(0, len(screen), 3):
            rgb = screen[i:i + 3]
            shades = seen.get(rgb)
            if shades is None:
                lit = led(int.from_bytes(rgb, "big"))
                shades = seen[rgb] = [_mix(PANEL, lit, (k + 1) / self.shades) for k in range(self.shades)]
            colours += shades
        return self._pose(int(pitch), int(roll))(colours) + self._strip(caption)

    # ---- the panel

    def _pose(self, pitch, roll):
        """A getter that picks each pixel of the tilted panel from the colour list
        above. Working one out is slow, so recent ones are kept."""
        key = (pitch, roll)
        if key in self._poses:
            self._poses.move_to_end(key)
            return self._poses[key]
        self._poses[key] = itemgetter(*self._map(pitch, roll))
        if len(self._poses) > 60:
            self._poses.popitem(last=False)
        return self._poses[key]

    def _dot(self):
        """Coverage (0 .. shades) of one LED's cell at quarter-pixel steps: a
        rounded square, 1 px in from the cell's edges."""
        n, r = self.led_px, max(1.0, self.led_px / 5.0)
        half = n / 2.0 - 1
        out = array("B")
        for j in range(4 * n):
            for i in range(4 * n):
                u, v = abs((i + 0.5) / 4 - n / 2.0) - half + r, abs((j + 0.5) / 4 - n / 2.0) - half + r
                d = math.hypot(max(u, 0.0), max(v, 0.0)) + min(max(u, v), 0.0) - r   # <0 inside
                out.append(int(max(0.0, min(1.0, 0.5 - d)) * self.shades + 0.5))
        return out

    def _map(self, pitch, roll):
        n, dot, shades = self.led_px, self._dot(), self.shades
        pw, ph = self.panel_w, self.panel_h
        turn, tip = math.radians(pitch * TURN), math.radians(roll * TIP)
        ct, st, ca, sa = math.cos(turn), math.sin(turn), math.cos(tip), math.sin(tip)
        eye = EYE * ph
        cx, cy = pw / 2.0, ph / 2.0
        x_max, y_max, cell = W * n, H * n, 4 * n
        out = []
        add = out.append
        for py in range(ph):
            dy = py + 0.5 - cy
            for px in range(pw):
                dx = px + 0.5 - cx
                # Undo the turn (rim to the left = counter-clockwise), then the tip:
                # the panel is a plane tipped about its middle row, seen from `eye`.
                x, y = dx * ct - dy * st, -(dx * st + dy * ct)
                y = y * eye / (eye * ca - y * sa)
                x = x * (eye + y * sa) / eye
                sx, sy = x + cx - self.left, cy - y - self.top
                if 0 <= sx < x_max and 0 <= sy < y_max:
                    cover = dot[int(sy * 4) % cell * cell + int(sx * 4) % cell]
                    add((int(sy // n) * W + int(sx // n)) * shades + cover if cover else 0)
                else:
                    add(0)
        return out

    # ---- the caption

    def _strip(self, text):
        strip = self._strips.get(text)
        if strip is None:
            img = [PANEL] * (self.width * self.caption_h)
            s, lines = self.scale, self.lines[text]
            pitch = (self.font.line_height + 2) * s
            top = (self.caption_h - 8 - len(lines) * pitch) // 2 if lines else 0
            for i, line in enumerate(lines):
                left = (self.width - self.font.width(line) * s) // 2
                for x, y in self.font.ink(line):
                    for yy in range(s):
                        at = (top + i * pitch + y * s + yy) * self.width + left + x * s
                        img[at:at + s] = [INK] * s
            strip = self._strips[text] = tuple(img)
        return strip
