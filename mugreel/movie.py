"""MP4s, with sound. This is the only part that needs ffmpeg."""
import os
import shutil
import subprocess
import tempfile

from . import sound

HELP = """MP4s need ffmpeg (GIFs don't). Any one of these gets it:
  pip install imageio-ffmpeg      brings its own copy
  brew install ffmpeg             macOS
  sudo apt install ffmpeg         Debian, Ubuntu
  winget install ffmpeg           Windows"""


def find_ffmpeg():
    path = shutil.which("ffmpeg")
    if path is None:
        try:
            import imageio_ffmpeg
            path = imageio_ffmpeg.get_ffmpeg_exe()
        except (ImportError, RuntimeError):
            raise SystemExit(HELP)
    return path


def write(path, width, height, fps, runs, events, spans, pcm=()):
    """runs: [(pixels, count)], as for gif.Writer; events, spans, pcm: see sound.write_wav."""
    ffmpeg = find_ffmpeg()
    with tempfile.TemporaryDirectory() as tmp:
        audio = []
        if any(e[2] for e in events) or pcm:
            wav = os.path.join(tmp, "sound.wav")
            sound.write_wav(events, spans, wav, pcm)
            audio = ["-i", wav, "-c:a", "aac", "-b:a", "128k", "-shortest"]
        cmd = [ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
               "-s", "%dx%d" % (width, height), "-r", str(fps), "-i", "-"] + audio + [
               "-vf", "scale=iw*2:ih*2:flags=neighbor,format=yuv420p", "-c:v", "libx264", "-crf", "20",
               "-movflags", "+faststart", path]
        proc = subprocess.Popen(cmd, stdin=subprocess.PIPE)
        try:
            for pixels, count in runs:
                rgb = {c: c.to_bytes(3, "big") for c in set(pixels)}
                frame = b"".join(map(rgb.__getitem__, pixels))
                for _ in range(count):
                    proc.stdin.write(frame)
            proc.stdin.close()
        except BrokenPipeError:
            pass
        if proc.wait():
            raise RuntimeError("ffmpeg couldn't write %s (its message is above)" % path)
