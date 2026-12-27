"""mugsim's simulated mug, changed for filming: its clock only moves when the app
waits, its motion sensor is worked by the script, the web gives canned answers
and sounds are written down."""
import math
import threading
import types

from .sim import fakes
from .sim.fakes import (AppStopped, install_global_shims, make_esp32, make_micropython, make_micropyxel,
                        make_mpy_message, make_mpyvm_event, make_time)
from .sound import add_sound_api

__all__ = ["AppStopped", "Clock", "Sensor", "Session", "install_global_shims", "make_audio_service",
           "make_esp32", "make_g_sensor", "make_micropython", "make_micropyxel", "make_mpy_message", "make_mpyvm_event", "make_requests",
           "make_time"]


class Clock:
    """Virtual time: only Session.on_time() moves it."""

    def __init__(self, epoch, ticks_ms=1000.0):
        self.now = float(ticks_ms)
        self.base = float(epoch) - self.now / 1000.0

    def ticks_ms(self):
        return self.now

    def epoch(self):
        return self.base + self.now / 1000.0


class Session(fakes.Session):
    """The app's own computing takes no time, except TICK_MS per call into the
    device, so a loop that polls the clock or the button without sleeping still
    gets somewhere. on_time(ms) is called to let time pass."""

    TICK_MS = 0.02

    def __init__(self, clock, on_time):
        super().__init__(clock)
        self.on_time = on_time
        self.sounds = []                    # see sound.py
        self.pcm = []                       # audio_service playback: [(ms, 48 kHz PCM bytes)]

    def check(self):
        if threading.current_thread() is self.thread:
            if self.stop_reason is not None:
                raise AppStopped(self.stop_reason)
            self.deliver()
            self.on_time(self.TICK_MS)

    def sleep_ms(self, ms):
        self.check()
        self.on_time(max(0.0, float(ms)))

    def monotonic(self):
        return self.clock.now / 1000.0

    def publish(self):
        palette = self.palette
        self.frame = b"".join(palette[c].to_bytes(3, "big") for c in self.fb)

    def add_sounds(self, micropyxel):
        add_sound_api(micropyxel, self)


class Sensor:
    """How the mug is held, in degrees: pitch + = rim tipped to the left, roll + =
    rim tipped away from you, as measured on a real mug; yaw is its turn on the
    table (0-360). jolt is extra acceleration in g (a shake)."""

    def __init__(self):
        self.pitch = self.roll = self.yaw = 0.0
        self.jolt = (0.0, 0.0, 0.0)

    def accel(self):
        p, r = math.radians(self.pitch), math.radians(self.roll)
        # Upright at rest is (0, 0, 1) g; tipping left gives -x, tipping toward you -y.
        still = -math.sin(p), math.sin(r), math.cos(p) * math.cos(r)
        return tuple(a + b for a, b in zip(still, self.jolt))


def make_g_sensor(session, sensor):
    """mugsim's g_sensor, reading `sensor`. No gyro and no events."""
    m = fakes.make_g_sensor(session, [0.0, 0.0])

    def get_euler():
        session.check()
        return float(sensor.yaw) % 360.0, float(sensor.pitch), float(sensor.roll)   # yaw, pitch, roll

    def get_accel():
        session.check()
        return sensor.accel()

    m.get_euler, m.get_accel = get_euler, get_accel
    m.get_attitude = lambda: get_euler() + m.get_gyro() + sensor.accel()
    return m


def make_audio_service(session):
    """mugsim's audio_service; what the app plays is kept for movies (session.pcm),
    and recordings hear mugsim's made-up stand-in sound."""
    return fakes.make_audio_service(session, out=lambda pcm, start: session.pcm.append((start, pcm)))


def make_requests(session, web):
    """The firmware's `requests`, answering from `web`: [(address prefix, status,
    body)]. Nothing goes online, so a reel comes out the same every time and
    can't show where its maker lives."""
    import json as _json
    m = types.ModuleType("requests")

    class Response:
        def __init__(self, status, body):
            self.status_code, self.reason, self.headers = status, b"OK" if status < 400 else b"Error", {}
            self.encoding, self.content, self.raw = "utf-8", body, None

        @property
        def text(self):
            return self.content.decode(self.encoding)

        def json(self):
            return _json.loads(self.content)

        def close(self):
            pass

    def request(method, url, *args, **kwargs):
        session.check()
        for prefix, status, body in web:
            if url.startswith(prefix):
                return Response(status, body)
        print("(mugreel) no answer set for %s, so the app sees no network; see mug.web()" % url)
        raise OSError(-202, "no network")

    m.request = request
    for verb in ("head", "get", "post", "put", "patch", "delete"):
        setattr(m, verb, (lambda v: lambda url, *a, **kw: request(v.upper(), url, *a, **kw))(verb))
    return m
