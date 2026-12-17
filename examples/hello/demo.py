"""Films the marble app: python3 demo.py"""
import os

from mugreel import Reel

here = os.path.dirname(os.path.abspath(__file__))
mug = Reel(here)

mug.caption("A marble on your mug")
mug.wait(1.5)

mug.caption("Tilt: it rolls")
mug.tilt(right=15, seconds=1.0)
mug.tilt(left=15, toward=8, seconds=1.2)
mug.tilt(away=18, seconds=0.8)
mug.wait(0.6)

mug.caption("Tap: another colour")
for _ in range(3):
    mug.tap()
    mug.wait(0.6)

mug.caption("Shake: confetti!")
mug.shake(0.8)
mug.wait(1.4)

mug.caption("Double tap: back to the middle")
mug.tap(2)
mug.wait(1.6)

mug.save(os.path.join(here, "demo.gif"))
