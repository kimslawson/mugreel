"""python3 -m unittest discover -s tests   (from the repository's top folder)"""
import contextlib
import io
import json
import os
import random
import struct
import sys
import tempfile
import unittest
import wave

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from mugreel import AppError, Reel, gif, sound  # noqa: E402

HELLO = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "examples", "hello")


def read_gif(data):
    """[(w*h colours, delay)]: a plain decoder, to check the writer against."""
    w, h = struct.unpack("<HH", data[6:10])
    canvas, at, frames, delay, clear_i = [None] * (w * h), 13, [], 0, None
    while data[at] != 0x3B:
        if data[at] == 0x21:
            if data[at + 1] == 0xF9:
                delay, clear_i = struct.unpack("<HB", data[at + 4:at + 7])
            at += 2
            while data[at]:
                at += data[at] + 1
            at += 1
            continue
        x0, y0, iw, ih, flags = struct.unpack("<HHHHB", data[at + 1:at + 10])
        n = 2 << (flags & 7)
        table = [int.from_bytes(data[at + 10 + 3 * i:at + 13 + 3 * i], "big") for i in range(n)]
        at += 10 + 3 * n
        bits, at, packed = data[at], at + 1, b""
        while data[at]:
            packed += data[at + 1:at + 1 + data[at]]
            at += data[at] + 1
        at += 1
        stream, pos = int.from_bytes(packed, "little"), 0
        clear, size, codes, last, out = 1 << bits, bits + 1, [], None, []
        while True:
            code = stream >> pos & (1 << size) - 1
            pos += size
            if code == clear:
                codes, size, last = [(i,) for i in range(clear)] + [None, None], bits + 1, None
                continue
            if code == clear + 1:
                break
            entry = codes[code] if code < len(codes) else last + last[:1]
            out += entry
            if last is not None and len(codes) < 4096:
                codes.append(last + entry[:1])
            if len(codes) == 1 << size and size < 12:
                size += 1
            last = entry
        assert len(out) == iw * ih, (len(out), iw * ih)
        for i, c in enumerate(out):
            if c != clear_i:
                canvas[(y0 + i // iw) * w + x0 + i % iw] = table[c]
        frames.append((tuple(canvas), delay))
    return frames


class Gif(unittest.TestCase):
    def write(self, frames, w, h):
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "t.gif")
            with gif.Writer(path, w, h, 25) as out:
                for f in frames:
                    out.add(f)
            with open(path, "rb") as fh:
                return read_gif(fh.read())

    def test_round_trip(self):
        rng = random.Random(1)
        for colours in (1, 2, 5, 17, 200):
            palette = [rng.randrange(1 << 24) for _ in range(colours)]
            a = tuple(rng.choice(palette) for _ in range(120 * 90))      # noise: fills the code table
            b = a[:3000] + tuple(rng.choice(palette) for _ in range(500)) + a[3500:]
            c = (palette[0],) * (120 * 90)
            got = [f for f, _ in self.write([a, b, c], 120, 90)]
            self.assertEqual(got, [a, b, c] if len({a, b, c}) == 3 else [a])

    def test_still_frames_merge(self):
        a, b = (0,) * 100, (0,) * 99 + (0xFF0000,)
        self.assertEqual(self.write([a] * 5 + [b] * 2, 10, 10), [(a, 20), (b, 8)])

    def test_too_many_colours(self):
        a = tuple(range(0, 400 * 1000, 1000))
        (got, _), = self.write([a], 20, 20)
        for want, have in zip(a, got):
            for s in (16, 8, 0):
                self.assertLess(abs((want >> s & 255) - (have >> s & 255)), 64)


class Reels(unittest.TestCase):
    def app(self, source, **files):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        for name, text in dict(files, __main__=source).items():
            with open(os.path.join(folder.name, name + ".py"), "w") as fh:
                fh.write(text)
        mug = Reel(folder.name)
        self.addCleanup(mug.close)
        return mug

    def quiet(self):
        return contextlib.redirect_stdout(io.StringIO())

    def test_same_every_time(self):
        out = []
        for _ in range(2):
            with tempfile.TemporaryDirectory() as tmp, self.quiet():
                mug = Reel(HELLO)
                mug.caption("Hi")
                mug.tilt(right=15, seconds=0.5)
                mug.shake(0.3)
                mug.save(os.path.join(tmp, "a.gif"))
                with open(os.path.join(tmp, "a.gif"), "rb") as fh:
                    out.append(fh.read())
        self.assertEqual(*out)

    def test_taps(self):
        mug = self.app("import mpy_button, time\nseen = []\nwhile True:\n    e = mpy_button.get()\n"
                       "    if e: seen.append(e)\n    time.sleep_ms(10)")
        mug.tap()
        mug.wait(0.5)
        mug.tap(2)
        mug.wait(0.5)
        self.assertEqual(mug.find("seen"), ["click", "double"])
        mug.hold(1.2)
        self.assertFalse(mug.running)

    def test_tilt_directions(self):
        mug = self.app("import g_sensor, time\nwhile True:\n    e, a = g_sensor.get_euler(), g_sensor.get_accel()\n"
                       "    time.sleep_ms(20)")
        mug.tilt(left=20, toward=10)
        mug.wait(1)
        self.assertEqual(mug.find("e"), (0.0, 20.0, -10.0))
        self.assertLess(mug.find("a")[0], -0.3)
        self.assertLess(mug.find("a")[1], -0.1)

    def test_time_is_virtual(self):
        mug = self.app("import time\nstart = time.ticks_ms()\nwhile time.ticks_diff(time.ticks_ms(), start) < 2000:\n"
                       "    pass\ndone = time.gmtime()[:6]\nwhile True: time.sleep(1)")      # never sleeps
        mug.wait(3)
        self.assertEqual(mug.find("done"), (2026, 1, 1, 10, 10, 2))

    def test_web_and_memory(self):
        mug = self.app("import esp32, requests, time\nn = esp32.NVS('me').get_i32('n')\n"
                       "r = requests.get('http://x.test/a?b=1').json()\n"
                       "try:\n    requests.get('http://other.test')\nexcept OSError:\n    cut_off = True\n"
                       "while True: time.sleep(1)")
        mug.web("http://x.test/", json={"t": 21})
        mug.nvs("me", n=7)
        with self.quiet():
            mug.wait(0.1)
        self.assertEqual((mug.find("n"), mug.find("r"), mug.find("cut_off")), (7, {"t": 21}, True))

    def test_errors_reach_the_script(self):
        mug = self.app("import time\ntime.sleep(1)\n1 / 0")
        mug.wait(0.5)
        with self.assertRaises(AppError) as caught:
            mug.wait(1)
        self.assertIn("ZeroDivisionError", str(caught.exception))

    def test_worlds_stay_apart(self):
        """The app's json.py, folder and print() are its own; the script keeps its own."""
        here = os.getcwd()
        mug = self.app("import json, time\nwhile True: time.sleep(1)", json="mine = True")
        mug.wait(0.2)
        import json as now
        self.assertIs(now, json)
        self.assertTrue(mug.find("json").mine)
        self.assertEqual(os.getcwd(), here)

    def test_skip_is_off_camera(self):
        mug = Reel(HELLO)
        self.addCleanup(mug.close)
        mug.skip(2)
        mug.wait(1)
        self.assertEqual(mug.seconds, 1)

    def test_sound(self):
        mug = self.app("import micropyxel as p, time\np.init(start_audio=True)\np.sounds(0).set('a2', 's', '7', 'n', 60)\n"
                       "p.channels(0).set_gain(1)\ntime.sleep(1)\np.play(0, 0)\nwhile True: time.sleep(1)")
        mug.skip(0.4)
        mug.wait(2)
        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "a.wav")
            sound.write_wav(mug._session.sounds, mug._spans, path)
            with wave.open(path) as w:
                self.assertEqual(w.getnframes(), 2 * sound.RATE)
                data = struct.unpack("<%dh" % w.getnframes(), w.readframes(w.getnframes()))
        loud = [i for i, v in enumerate(data) if v]
        self.assertAlmostEqual(loud[0] / sound.RATE, 0.6, delta=0.01)        # 1 s, less the 0.4 skipped
        self.assertAlmostEqual((loud[-1] - loud[0]) / sound.RATE, 0.5, delta=0.01)
        flips = sum(a < 0 <= b for a, b in zip(data, data[1:]))
        self.assertAlmostEqual(flips / 0.5, 440, delta=5)


if __name__ == "__main__":
    unittest.main()
