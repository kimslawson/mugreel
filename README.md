# mugreel

Demo GIFs and movies of your PixelMug app, made by running the app itself.

![A marble rolling, changing colour and showering confetti](examples/hello/demo.gif)

Write a few lines saying what the mug's user does, and mugreel plays your
unmodified app to the camera: taps, tilts, shakes, captions and all. You don't
need a mug, and for GIFs you don't need anything but Python 3.9 or newer.

## Quick start

```sh
git clone https://github.com/kimslawson/mugreel && cd mugreel
python3 -m mugreel examples/hello -o hello.gif --caption "Hello, mug"
```

Point it at your own Studio project (the folder with `mpy/` in it) for an
8-second GIF of how it starts. To show it being used, write a script:

```python
from mugreel import Reel

mug = Reel("path/to/my-app")

mug.caption("Tilt: the marble rolls")
mug.tilt(right=15, seconds=1)

mug.caption("Tap: another colour")
mug.tap()
mug.wait(1.5)

mug.save("demo.gif")
```

`pip install .` from this folder lets such a script run from anywhere, and adds
a `mugreel` command. [examples/hello/demo.py](examples/hello/demo.py) made the
GIF above.

## New to this? Step by step

1. **Check that you have Python** 3.9 or newer: `python3 --version` in a terminal
   (`py --version` on Windows). If it's missing, get it from
   [python.org](https://www.python.org/downloads/).
2. **Get mugreel**: `git clone https://github.com/kimslawson/mugreel`, or on GitHub
   **Code → Download ZIP** and unzip it. `cd` into the folder.
3. **Make the example GIF**: `python3 -m mugreel examples/hello -o hello.gif`. Open
   `hello.gif` in a browser or image viewer.
4. **Film your app's start**: `python3 -m mugreel path/to/my-app -o my-app.gif`, where
   `my-app` is the folder with `mpy/` in it.
5. **Show it being used**: copy [examples/hello/demo.py](examples/hello/demo.py), change
   the path and the steps, and run it with `python3 demo.py`. Each line is something the
   mug's user does or a caption to show.

## FAQ

**Do I need the mug?** No. mugreel plays your app on a simulated mug, the same one
[mugsim](https://github.com/kimslawson/mugsim) uses. Nothing goes online either:
`mug.web()` gives your app canned answers, so no real location or account shows up in a
GIF.

**GIF or movie?** GIFs need only Python, and play anywhere. Movies (`.mp4`) have sound
and smoother edges, and need ffmpeg (`pip install ".[mp4]"`).

**My GIF is huge.** Tilting redraws the whole mug, so tilt less, or use `led=10` or
`fps=20`. See *Keeping GIFs small*.

**Will the same script make the same GIF?** Yes. Only the script's calls move time, and
`seed=` fixes the app's random numbers.

**Can a script react to the app**, to play a game? Yes: `mug.find("name")` reads a
variable inside the app and `mug.pixel(x, y)` reads an LED. See *Playing a game*.

**Can I use it to test my app?** Yes. A script can check variables, LEDs and what the
app reported, so it makes a good automatic test. mugui's own tests run this way.

## What the user does

| Call | |
| --- | --- |
| `mug.wait(seconds)` | let the app run |
| `mug.tap()`, `mug.tap(2)`, `mug.tap(3)` | tap, double tap, triple tap |
| `mug.hold(seconds)` | press and hold; from 1 s the firmware quits the app |
| `mug.tilt(left=, right=, away=, toward=)` | tip the rim that many degrees and keep it there; add `seconds=` to hold it that long and come back level |
| `mug.turn(degrees, seconds)` | turn the mug round on the table, smoothly (360 within 3 s is mugui's `"spin"`) |
| `mug.level()` | upright again |
| `mug.shake(seconds)` | shake it |
| `mug.message(text)` | a message from the app's Bot (`pushMessage`), for the app's `mpy_message.onMessage` callback |
| `mug.events` | what the app has reported with `mpyvm_event.report()` (what the Bot and WebApp would get as `mpyVmEvent`s), oldest first |
| `mug.caption("...")` | the text underneath, until the next one; long ones wrap |
| `mug.skip(seconds)` | let the app run off camera, past a slow start for example |
| `mug.save("demo.gif")` | write what's been filmed: `.gif`, or `.mp4` with sound |

The mug in the picture tips as you tilt it. Only these calls move time, so a reel
comes out the same every time you make it.

## Setting the scene

```python
mug = Reel("my-app", start="2026-12-21T16:00Z", seed=3)
mug.web("http://api.example.com/weather", json={"temp": 21})
mug.nvs("my-app", level=4)
mug.stand_in("temp", my_fake_temp_module)
```

- **`start`** is the mug's clock, in UTC. **`seed`** is for the app's random numbers:
  try a few to find a good-looking game.
- **`web`** answers requests to addresses starting with that one. Everything else
  fails as if there were no Wi-Fi. mugreel never goes online, so your location or
  account can't end up in a GIF.
- **`nvs`** is what the mug remembers from earlier (`esp32.NVS`), ints and bytes.
- **`stand_in`** supplies a firmware module mugreel doesn't have.

`web` can be changed at any time; `nvs` and `stand_in` come before the first `wait`.

`Reel` also takes `fps` (10, 20, 25 or 50; normally 25) and `led`, the size of an
LED in pixels (normally 14).

## Playing a game

The app stands still between calls, so a script can look inside it and react.
`mug.find("name")` is the app's variable of that name, in whatever function is
running or among the globals of `__main__.py`. `mug.pixel(x, y)` is an LED's colour.

```python
mug.wait(1)
game = mug.find("game")
while game.state == "play" and mug.seconds < 30:
    mug.tilt(right=2 * (game.ball_x - game.bat_x))
    mug.wait(0.04)
```

## Movies

`.mp4` files have the app's sounds (`micropyxel.play`, and PCM played through
`audio_service`) and smoother edges. They need
ffmpeg: `pip install ".[mp4]"` brings a copy, or install it the usual way for your
system.

## Keeping GIFs small

What costs is tilting, since it redraws the whole mug. Still moments cost nothing.
If a GIF is too big, tilt less, or use `Reel(..., led=10)` or `fps=20`.
`save(path, smooth=True)` gives GIFs the movies' soft edges at over twice the size.

## What it can't show

mugreel uses [mugsim](https://github.com/kimslawson/mugsim)'s simulated mug, and so
shares its limits: no images, tilemaps or BDF fonts, no Bot or WebApp side, and
desktop Python rather than MicroPython. Also:

- The app's own computing takes no time, so a slow app looks faster than on the mug.
- Apps that use `asyncio` or start threads aren't supported.
- The gyro reads zero and there are no motion events; tilt and acceleration work.
- Of the sound effects only fades are played, and `playm` is ignored. The mug's
  speaker is faint below 1 kHz; the movie isn't.
- `audio_service` works as in mugsim: what an app plays through it (PCM) is in the
  movie, and its microphone hears a made-up sound.

## Working on mugreel

```sh
python3 -m unittest discover -s tests
```

`mugreel/sim/` holds exact copies of mugsim's files: change them there.
