"""mugreel APP [-o demo.gif]: film an app for a few seconds, without a script."""
import argparse

from . import Reel, __version__


def main():
    ap = argparse.ArgumentParser(prog="mugreel", description="Film a PixelMug app: demo.gif from the app itself. "
                                 "For taps, tilts and changing captions, write a short script (see the README).")
    ap.add_argument("app", help="the project folder (with mpy/ in it)")
    ap.add_argument("-o", "--out", default="demo.gif", help="a .gif or .mp4 (default: demo.gif)")
    ap.add_argument("-s", "--seconds", type=float, default=8, help="how long (default: 8)")
    ap.add_argument("-c", "--caption", default="", help="text under the mug")
    ap.add_argument("--start", default="2026-01-01T10:10Z", help="the mug's clock, UTC (default: %(default)s)")
    ap.add_argument("--seed", type=int, default=0, help="for the app's random numbers")
    ap.add_argument("--version", action="version", version=__version__)
    a = ap.parse_args()
    mug = Reel(a.app, start=a.start, seed=a.seed)
    mug.caption(a.caption)
    mug.wait(a.seconds)
    mug.save(a.out)


if __name__ == "__main__":
    main()
