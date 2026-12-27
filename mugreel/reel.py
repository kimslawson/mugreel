"""Reel: runs a mug app on virtual time, with a script for its user.

The app runs unmodified in its own thread, but never at the same time as the
script: wait() lets it run for exactly that many frames and then stops it dead.
So a reel is the same every time, and the script can look at the app (or steer
it) between any two frames."""
import builtins
import calendar
import datetime
import json as _json
import os
import random
import shutil
import sys
import tempfile
import threading
import time
import weakref

from . import device, gif, movie
from .font import CaptionFont
from .picture import Picture

STAND_INS = ("micropyxel", "mpy_button", "micropython", "time", "requests", "urequests", "esp32",
             "g_sensor", "audio_service", "mpy_message")


class AppError(Exception):
    """The app stopped with an error (its own traceback is shown above this one)."""


class _AppOutput:
    """The app's print()s, marked as such."""

    def __init__(self, out):
        self.out, self.fresh = out, True

    def write(self, s):
        for part in s.splitlines(True):
            self.out.write(("app: " if self.fresh else "") + part)
            self.fresh = part.endswith("\n")
        return len(s)

    def flush(self):
        self.out.flush()


class Reel:
    """A mug running an app, being filmed.

    app     the project folder (with mpy/ in it), or the mpy folder itself
    start   the mug's clock when the app starts, UTC
    seed    for the app's random numbers: another seed, another game
    fps     10, 20, 25 or 50 (GIF timing can't do others exactly)
    led     size of an LED in the picture, in pixels
    """

    def __init__(self, app, start="2026-01-01T10:10Z", seed=0, fps=25, led=14):
        app = os.path.abspath(os.fspath(app))
        self._mpy = next((d for d in (os.path.join(app, "mpy"), app)
                          if os.path.isfile(os.path.join(d, "__main__.py"))), None)
        if self._mpy is None:
            raise FileNotFoundError("no app in %s (looked for mpy/__main__.py and __main__.py)" % app)
        if fps not in (10, 20, 25, 50):
            raise ValueError("fps must be 10, 20, 25 or 50")
        self.fps, self.led, self.seed = fps, led, seed
        self._frame_ms = 1000.0 / fps
        epoch = calendar.timegm(datetime.datetime.strptime(start.rstrip("Zz"), "%Y-%m-%dT%H:%M").timetuple())
        self._clock = device.Clock(epoch, ticks_ms=1000.0 + seed % 100000 * 7)
        self._next = self._clock.now + self._frame_ms
        self._session = device.Session(self._clock, self._pass_time)
        self._session.button.on_long_press = self._firmware_exit
        self._sensor, self._aim, self._wobble = device.Sensor(), [0.0, 0.0], 0.0
        self._web, self._nvs, self._extra = [], {}, {}
        self._caption, self._filming = "", True
        self._frames, self._spans = [], []      # [(screen, caption, pitch, roll)], [[from ms, to ms]]
        self._left = 0                          # frames until the script's turn
        self._app_turn, self._script_turn = threading.Semaphore(0), threading.Semaphore(0)
        self._error = None
        self._world = {}                        # the app's sys.modules entries while the script runs

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()

    # ---- before the app starts

    def _before_start(self, what):
        if self._session.thread is not None:
            raise RuntimeError("%s has to come before the first wait(), tap() or tilt(): the app has started" % what)

    def web(self, url, json=None, text=None, status=200):
        """Answer the app's web requests to addresses starting with `url`. Other
        requests fail, as they do without Wi-Fi: reels never go online."""
        body = _json.dumps(json) if text is None else text
        self._web.insert(0, (url, status, body.encode()))

    def nvs(self, namespace, **values):
        """What the mug remembers from before (esp32.NVS): ints and bytes."""
        self._before_start("nvs()")
        self._nvs.setdefault(namespace, {}).update(values)

    def stand_in(self, name, module):
        """Give the app `module` (any object) when it imports `name`: for firmware
        modules mugreel doesn't have, such as temp."""
        self._before_start("stand_in()")
        self._extra[name] = module

    # ---- filming

    def caption(self, text=""):
        """Show `text` under the mug from now on (nothing: no caption)."""
        self._caption = text

    def wait(self, seconds):
        """Let the app run this long."""
        self._run(max(1, round(seconds * self.fps)))

    def skip(self, seconds):
        """Let the app run this long off camera."""
        filming, self._filming = self._filming, False
        self.wait(seconds)
        self._filming = filming

    def tap(self, times=1):
        """Tap the touch area, or double tap (2), triple tap (3)... The app hears
        about a single tap 0.25 s later: the firmware waits for a second one."""
        for i in range(times):
            if i:
                self._run(self._count(0.08))
            self._session.button.press()
            self._run(self._count(0.08))
            self._session.button.release()

    def message(self, text):
        """A message from the app's Bot (rpc.pushMessage): the app gets it through
        mpy_message.onMessage's callback."""
        self._session.inbox.append(str(text))

    def hold(self, seconds):
        """Keep a finger on the touch area. From 1 s the firmware quits the app."""
        self._session.button.press()
        self.wait(seconds)
        self._session.button.release()

    def tilt(self, left=0, right=0, away=0, toward=0, seconds=None):
        """Tip the mug's rim this many degrees, and leave it there; with `seconds`,
        hold it that long and then bring it back level."""
        self._aim = [float(left - right), float(away - toward)]
        if seconds is not None:
            self.wait(seconds)
            self.level()

    def turn(self, degrees=360, seconds=2.0):
        """Turn the mug on the table this many degrees (+ = the way its yaw reading
        counts up), smoothly, over `seconds`. A full turn within 3 s is mugui's "spin"."""
        n = max(1, self._count(seconds))
        for _ in range(n):
            self._sensor.yaw = (self._sensor.yaw + degrees / n) % 360.0
            self._run(1)

    def level(self):
        """Hold the mug upright again."""
        self._aim = [0.0, 0.0]

    def shake(self, seconds=1.0):
        """Shake the mug: about six times a second, the force on it swings from over
        2 g (and to one side) down to almost none, as in a real shake."""
        stroke = self._count(0.08)
        for i in range(self._count(seconds)):
            n = i // stroke
            side = 1 if n % 4 == 0 else -1
            self._sensor.jolt = (1.2 * side, 0.3 * side, 1.1) if n % 2 == 0 else (0.0, 0.0, -1.0)
            self._wobble = 6.0 if n % 2 == 0 else -6.0
            self._run(1)
        self._sensor.jolt, self._wobble = (0.0, 0.0, 0.0), 0.0

    # ---- looking

    @property
    def running(self):
        """False once the app has finished or been quit."""
        return self._session.thread is None or self._session.thread.is_alive()

    def pixel(self, x, y):
        """The colour of an LED now, as 0xRRGGBB."""
        i = (y * 32 + x) * 3
        return int.from_bytes(self._session.frame[i:i + 3], "big")

    def find(self, name):
        """The app's variable called `name`, wherever it is now: in the functions
        it's running, innermost first, or a global of its __main__.py."""
        thread = self._session.thread
        frame = sys._current_frames().get(thread.ident) if thread else None
        space = {}
        while frame is not None:
            if frame.f_code.co_filename.startswith(self._dir):
                if name in frame.f_locals:
                    return frame.f_locals[name]
                space = frame.f_globals
            frame = frame.f_back
        if name in space:
            return space[name]
        raise NameError("the app has no variable %r right now" % name)

    # ---- output

    @property
    def seconds(self):
        """Length of the reel so far."""
        return len(self._frames) / self.fps

    def save(self, path, smooth=None):
        """Write everything filmed so far: .gif, or .mp4 (with sound).

        smooth: soft LED edges and every little wobble of a tilting mug. Normally
        movies have it and GIFs don't, as it more than doubles a GIF's size."""
        path = os.path.abspath(os.fspath(path))
        kind = os.path.splitext(path)[1].lower()
        if kind not in (".gif", ".mp4"):
            raise ValueError("save to a .gif or an .mp4, not %r" % os.path.basename(path))
        if not self._frames:
            raise RuntimeError("nothing filmed yet: wait() a while first")
        started = time.time()
        tilting = any(p or r for _, _, p, r in self._frames)
        smooth = kind == ".mp4" if smooth is None else smooth
        pic = Picture(CaptionFont(), self.led, tilting, {f[1] for f in self._frames}, shades=4 if smooth else 1)
        runs = self._runs(pic, 1 if smooth else 3)
        if kind == ".gif":
            with gif.Writer(path, pic.width, pic.height, self.fps) as out:
                for pixels, count in runs:
                    out.add(pixels, count)
        else:
            movie.write(path, pic.width, pic.height, self.fps, runs, self._session.sounds, self._spans,
                        self._session.pcm)
        print("wrote %s: %.1f s, %d x %d, %d KB (took %.0f s)" % (
            path, self.seconds, pic.width, pic.height, os.path.getsize(path) // 1024, time.time() - started))

    def _runs(self, pic, wobble):
        """[(pixels, count)]: the frames, with repeats counted instead of redrawn.
        The shown tilt follows the mug in steps of at least `wobble` degrees."""
        last, count = None, 0
        shown = [0, 0]
        for screen, caption, *tilt in self._frames:
            shown = [t if t == 0 or abs(t - s) >= wobble else s for t, s in zip(tilt, shown)]
            f = (screen, caption, *shown)
            if f != last:
                if count:
                    yield pic.frame(*last), count
                last, count = f, 0
            count += 1
        yield pic.frame(*last), count

    def close(self):
        """Stop the app. (Not needed at the end of a script.)"""
        s = self._session
        if s.thread is not None and s.thread.is_alive():
            s.stop_reason = "closed"
            self._hand_over(1)

    # ---- the hand-over between script and app

    def _count(self, seconds):
        return max(1, round(seconds * self.fps))

    def _run(self, frames):
        if self._session.thread is None:
            self._start()
        if not self.running:
            for _ in range(frames):             # the app is gone: a dark screen
                self._clock.now = self._next
                self._frame_over()
            return
        self._hand_over(frames)
        if self._error is not None:
            error, self._error = self._error, None
            raise AppError("%s: %s" % (type(error).__name__, error)) from error
        for _ in range(self._left):
            self._clock.now = self._next
            self._frame_over()

    def _hand_over(self, frames):
        self._left = frames
        self._swap(True)
        self._app_turn.release()
        self._script_turn.acquire()
        self._swap(False)

    def _swap(self, to_app):
        """Give the app its own modules, folder and print(); put the script's back."""
        if to_app:
            self._home = os.getcwd(), sys.stdout
            self._mine = {k: sys.modules.pop(k) for k in self._names if k in sys.modules}
            sys.modules.update(self._world)
            sys.path.insert(0, self._dir)
            os.chdir(self._dir)
            sys.stdout = _AppOutput(self._home[1])
            return
        self._world = {}
        for name, module in list(sys.modules.items()):
            if name in self._names or (getattr(module, "__file__", None) or "").startswith(self._dir):
                self._world[name] = sys.modules.pop(name)
        sys.modules.update(self._mine)
        if self._dir in sys.path:
            sys.path.remove(self._dir)
        os.chdir(self._home[0])
        sys.stdout = self._home[1]

    def _event(self, text):
        """What the app reported with mpyvm_event (an answer to the Bot, say): kept in
        self.events, and printed."""
        self.events.append(text)
        print(text)

    def _start(self):
        if not hasattr(self, "events"):
            self.events = []
        # A copy, like Studio's upload: what the app writes never lands in the project.
        self._dir = os.path.realpath(tempfile.mkdtemp(prefix="mugreel-"))
        weakref.finalize(self, shutil.rmtree, self._dir, True)
        shutil.copytree(self._mpy, self._dir, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__", ".*"))
        s = self._session
        self._world = {
            "micropyxel": device.make_micropyxel(s), "mpy_button": s.button.module(),
            "micropython": device.make_micropython(), "time": device.make_time(s),
            "requests": device.make_requests(s, self._web), "esp32": device.make_esp32(self._nvs),
            "g_sensor": device.make_g_sensor(s, self._sensor), "audio_service": device.make_audio_service(s),
            "mpy_message": device.make_mpy_message(s),
            "mpyvm_event": device.make_mpyvm_event(self._event)}
        self._world["urequests"] = self._world["requests"]
        self._world.update(self._extra)
        # Names the app owns: an app's font.py must win over any other font module.
        self._names = set(self._world) | {f.split(".")[0] for f in os.listdir(self._dir)}
        device.install_global_shims()
        s.thread = threading.Thread(target=self._app, daemon=True, name="mug-app")
        s.thread.start()

    def _app(self):
        self._app_turn.acquire()
        was, sys.dont_write_bytecode = sys.dont_write_bytecode, True
        random.seed(self.seed)
        try:
            path = os.path.join(self._dir, "__main__.py")
            with open(path, encoding="utf-8") as fh:
                code = compile(fh.read(), path, "exec")
            exec(code, {"__name__": "__main__", "__file__": path, "__builtins__": builtins})
        except SystemExit:
            pass
        except BaseException as error:          # shown in the script's thread
            self._error = error
        sys.dont_write_bytecode = was
        self._session.frame = bytes(len(self._session.frame))
        self._session.thread = threading.Thread()   # never alive: see running
        self._script_turn.release()

    def _firmware_exit(self):
        self._session.stop_reason = "long press"

    def _pass_time(self, ms):
        """Called in the app's thread: the clock moves on, frame by frame."""
        target = self._clock.now + ms
        while self._next <= target:
            self._clock.now = self._next
            self._frame_over()
            if self._left == 0:
                self._script_turn.release()
                self._app_turn.acquire()
            if self._session.stop_reason is not None:
                raise device.AppStopped(self._session.stop_reason)
        self._clock.now = target

    def _frame_over(self):
        now = self._clock.now
        if self._filming:
            s = self._sensor
            self._frames.append((self._session.frame, self._caption, round(s.pitch + self._wobble), round(s.roll)))
            if self._spans and self._spans[-1][1] == now - self._frame_ms:
                self._spans[-1][1] = now
            else:
                self._spans.append([now - self._frame_ms, now])
        self._next = now + self._frame_ms
        self._left -= 1
        self._session.button.tick()
        # A hand doesn't jump: the mug eases to where it's going.
        for axis, aim in zip(("pitch", "roll"), self._aim):
            at = getattr(self._sensor, axis)
            setattr(self._sensor, axis, aim if abs(aim - at) < 0.5 else at + (aim - at) * 0.5)
