"""Sounds: what the app plays through micropyxel is written down with its time,
then rendered the way Pyxel would play it (for MP4s; GIFs are silent).

Covered: sounds(i).set(...), channels(i) gain and detune, play (one sound or a
list, looping or not) and stop, and audio_service playback (PCM, mixed in). The
"f" (fade) effect is rendered, slides and vibrato play as plain notes, and
playm() is ignored. This is the clean sound: the mug's speaker is faint below
1 kHz (about -15 dB at 800 Hz, -28 dB at 500 Hz, measured 2026-12-26)."""
import random
import wave
from array import array

RATE = 44100
NOTES = ("c", "c#", "d", "d#", "e", "f", "f#", "g", "g#", "a", "a#", "b")
TRIANGLE, SQUARE, PULSE, NOISE = range(4)
TONE_GAIN = (1.0, 0.8, 0.8, 0.6)
NUM_CHANNELS, CHANNEL_GAIN = 4, 0.125


class Sound:
    def __init__(self):
        self.set("", "", "", "", 30)

    def set(self, notes, tones, volumes, effects, speed):
        self.notes = _notes(notes)
        self.tones = tones.replace(" ", "").lower() or "t"
        self.volumes = volumes.replace(" ", "") or "7"
        self.effects = effects.replace(" ", "").lower() or "n"
        self.speed = max(1, int(speed))

    def take(self):
        """This sound as it is now (the app may change it later)."""
        return self.notes, self.tones, self.volumes, self.effects, self.speed


class Gain:
    """A channel or a tone: settings the app can read back."""

    def __init__(self, gain):
        self.gain, self.detune = gain, 0

    def set_gain(self, gain):
        self.gain = float(gain)

    def get_gain(self):
        return self.gain

    def set_detune(self, cents):
        self.detune = cents

    def get_detune(self):
        return self.detune


def _notes(text):
    """'c3 e-3 r' or 'c3e-3r' as semitone numbers (None = rest)."""
    out, s, i = [], "".join(text.lower().split()), 0
    while i < len(s):
        name, i = s[i], i + 1
        if name == "r":
            out.append(None)
            continue
        n = NOTES.index(name)
        if s[i:i + 1] in ("#", "-"):
            n += 1 if s[i] == "#" else -1
            i += 1
        out.append(n + 12 * int(s[i]))
        i += 1
    return out


def add_sound_api(m, session):
    """Puts the sound calls on a micropyxel module; plays land in session.sounds."""
    sounds = [Sound() for _ in range(m.NUM_SOUNDS)]
    channels = [Gain(CHANNEL_GAIN) for _ in range(NUM_CHANNELS)]
    tones = [Gain(g) for g in TONE_GAIN]
    m.TONE_TRIANGLE, m.TONE_SQUARE, m.TONE_PULSE, m.TONE_NOISE = TRIANGLE, SQUARE, PULSE, NOISE

    def play(ch, snd, *args, **kwargs):
        session.check()
        loop = bool(kwargs.get("should_loop", kwargs.get("loop", False)))
        parts = [sounds[s].take() for s in (snd if isinstance(snd, (list, tuple)) else (snd,))]
        c = channels[ch]
        session.sounds.append((session.clock.ticks_ms(), ch, parts, c.gain, c.detune, loop,
                               [t.gain for t in tones]))

    def stop(ch=None):
        session.check()
        for c in range(NUM_CHANNELS) if ch is None else (ch,):
            session.sounds.append((session.clock.ticks_ms(), c, None, 0, 0, False, None))

    m.sounds, m.channels, m.tones = sounds.__getitem__, channels.__getitem__, tones.__getitem__
    m.play, m.stop, m.playm = play, stop, lambda *a, **k: None


def _wave(tone, phase):
    phase %= 1.0
    if tone == TRIANGLE:
        return 4.0 * abs(phase - 0.5) - 1.0
    return 1.0 if phase < (0.5 if tone == SQUARE else 0.25) else -1.0


def _render(buf, start, end, parts, gain, detune, loop, tone_gain):
    rng = random.Random(start)
    pos = start
    while pos < end:
        before = pos
        for notes, tones, volumes, effects, speed in parts:
            step = RATE * speed // 120
            for k, note in enumerate(notes):
                if pos >= end:
                    return
                tone = "tspn".index(tones[k % len(tones)])
                v = int(volumes[k % len(volumes)]) / 7.0 * gain * tone_gain[tone]
                if note is not None and v > 0:
                    inc = 440.0 * 2 ** ((note - 33) / 12.0 + detune / 1200.0) / RATE
                    fade = effects[k % len(effects)] == "f"
                    phase, held = 0.0, 1.0
                    for s in range(pos, min(pos + step, end)):
                        level = v * (1 - (s - pos) / step) if fade else v
                        if tone == NOISE:
                            phase += inc * 4
                            while phase >= 1.0:
                                phase -= 1.0
                                held = 1.0 if rng.random() < 0.5 else -1.0
                            buf[s] += held * level
                        else:
                            phase += inc
                            buf[s] += _wave(tone, phase) * level
                pos += step
        if not loop or pos == before:
            return


def write_wav(events, spans, path, pcm=()):
    """Render events to a WAV. spans: [(from ms, to ms)] of the recorded time, in
    order: sounds started while nothing was being recorded are left out. pcm:
    [(ms, bytes)] of 48 kHz 16-bit audio_service playback, mixed in where recorded."""
    total = sum(b - a for a, b in spans) / 1000.0
    buf = array("f", bytes(4 * int(total * RATE)))

    def place(ms):
        """Sample position of a moment, or None if it wasn't recorded."""
        at = 0.0
        for a, b in spans:
            if a <= ms < b:
                return int((at + ms - a) * RATE / 1000)
            at += b - a
        return None

    for i, (ms, ch, parts, gain, detune, loop, tone_gain) in enumerate(events):
        start = place(ms)
        if parts is None or start is None:
            continue
        # A channel plays one sound at a time: the next play or stop cuts this one.
        cut = next((place(e[0]) for e in events[i + 1:] if e[1] == ch), None)
        _render(buf, start, len(buf) if cut is None else cut, parts, gain, detune, loop, tone_gain)
    for ms, data in pcm:                        # 48 kHz chunks, nearest sample to RATE
        start = place(ms)
        if start is None:
            continue
        samples = array("h", data)
        if array("H", [1]).tobytes() != b"\x01\x00":
            samples.byteswap()
        for j in range(min(len(buf) - start, len(samples) * RATE // 48000)):
            buf[start + j] += samples[j * 48000 // RATE] / 32768.0
    peak = max(max(buf, default=0), -min(buf, default=0))
    scale = 32767 * (min(1.0, 0.9 / peak) if peak else 0)
    with wave.open(path, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(RATE)
        samples = array("h", (int(x * scale) for x in buf))
        if array("H", [1]).tobytes() != b"\x01\x00":
            samples.byteswap()
        w.writeframes(samples.tobytes())
