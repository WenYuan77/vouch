"""Cut the take into the film: footage inside the drawn browser window, captions
underneath, the cursor on top, narration mixed in.

    compose.py <take> <out.mp4> [--lang=zh] [--preview | --sound-only | --stills=name=seconds,...]
"""
import bisect, json, subprocess, sys, wave
from pathlib import Path

import cv2
import imageio_ffmpeg
import numpy as np

import geom as g
import music
import script

HERE = Path(__file__).resolve().parent
TAKE = HERE / "takes" / sys.argv[1]
OUT = Path(sys.argv[2])
PREVIEW = "--preview" in sys.argv
LANG = next((a.split("=")[1] for a in sys.argv if a.startswith("--lang=")), "en")
A = HERE / "assets" / LANG
VOICES = HERE / ("voice" if LANG == "en" else f"voice-{LANG}")
FPS = g.FPS

data = json.loads((TAKE / "events.json").read_text())
events = data["events"]
marks = {e["name"]: e["t"] for e in events if e["type"] == "mark"}
cursor_track = [(e["t"], e["x"], e["y"]) for e in events if e["type"] == "cursor"]
cursor_times = [c[0] for c in cursor_track]
clicks = [e["t"] for e in events if e["type"] == "click"]
panel_open_at = next(e["t"] for e in events if e["type"] == "panel")
url_times = [e["t"] for e in events if e["type"] == "url"]
icon_times = sorted(clicks[i] for i in (0,)) + [marks["leave"], marks["click2"]]  # on, off, on

frames = {name: sorted(map(tuple, data["frames"][name])) for name in ("shop", "panel")}
frame_times = {name: [f[0] for f in frames[name]] for name in frames}


def img(name: str, flags=cv2.IMREAD_UNCHANGED) -> np.ndarray:
    picture = cv2.imread(str(A / name), flags)
    assert picture is not None, name
    return picture


def voice(name: str) -> np.ndarray:
    raw = (VOICES / f"{name}.wav").read_bytes()
    start = raw.index(b"data") + 8
    return np.frombuffer(raw[start : start + (len(raw) - start) // 2 * 2], dtype="<i2").astype(np.float32) / 32768


RATE = 24000
voices = {name: voice(name) for name in script.LINES[LANG]}
captions = json.loads((A / "captions.json").read_text())

# ------------------------------------------------------------------ the cut
timeline = []          # (out_start, out_end, src_start, src_end, options, name)
narration = []         # (out_start, name)
narration.append((0.5, "intro"))
audio_free = 0.5 + len(voices["intro"]) / RATE
INTRO = max(script.INTRO_SECONDS, audio_free - 0.35)     # the card stays until its line is nearly said
cursor_out = INTRO
for name, (m0, o0), (m1, o1), line, options in script.SCENES:
    src0, src1 = marks[m0] + o0, marks[m1] + o1
    length = src1 - src0
    said = len(voices[line]) / RATE if line else 0.0
    start = cursor_out
    speak_at = max(start + 0.15, audio_free + 0.25) if line else None
    need = (speak_at - start + said + 0.3) if line and not options.get("spill") else 0.0
    if options.get("fit"):
        duration = max(need, 3.0)
    else:
        duration = max(length / options.get("speed", 1.0), need)
    timeline.append((start, start + duration, src0, src1, options, name))
    if line:
        narration.append((speak_at, line))
        audio_free = speak_at + said
    cursor_out = start + duration
footage_end = max(cursor_out, audio_free + 0.4)
if footage_end > cursor_out:   # let the last scene hold while the narration finishes
    s = timeline[-1]
    timeline[-1] = (s[0], footage_end, s[2], s[3], s[4], s[5])
outro_at = footage_end
narration.append((outro_at + 0.7, "outro"))
TOTAL = outro_at + max(script.OUTRO_SECONDS, 0.7 + len(voices["outro"]) / RATE + 0.9)

print(f"{'scene':9s} {'out':>13s}  {'src len':>7s} {'speed':>5s}")
for start, end, src0, src1, options, name in timeline:
    speed = (src1 - src0) / (end - start)
    print(f"{name:9s} {start:6.1f}-{end:5.1f}  {src1 - src0:7.1f} {speed:5.2f}")
for at, name in narration:
    print(f"   voice {name:8s} at {at:5.1f} for {len(voices[name]) / RATE:4.1f}s")
print(f"total {TOTAL:.1f}s")


def scene_at(t: float):
    for scene in timeline:
        if scene[0] <= t < scene[1]:
            return scene
    return timeline[-1]


def source_time(t: float) -> tuple[float, float, tuple]:
    """Footage time for output time t, and the playback speed there."""
    start, end, src0, src1, options, name = scene = scene_at(t)
    natural = (src1 - src0) / options.get("speed", 1.0) if not options.get("fit") else end - start
    played = min(t - start, natural)                       # then hold on the last frame
    speed = (src1 - src0) / natural
    return src0 + played * speed, (speed if t - start < natural else 1.0), scene


# ------------------------------------------------------------------ pictures
chrome = {}
for index in range(len(url_times)):
    for active in (0, 1):
        a = img(f"chrome-{index}-{active}-a.png", cv2.IMREAD_COLOR).astype(np.float32)
        b = img(f"chrome-{index}-{active}-b.png", cv2.IMREAD_COLOR).astype(np.float32)
        chrome[(index, active)] = (a, np.clip((b - a) / 255.0, 0, 1))      # colour, and how much footage shows through
intro_card = img("intro.png", cv2.IMREAD_COLOR)
outro_card = img("outro.png", cv2.IMREAD_COLOR)
cursor_png = cv2.resize(img("cursor.png"), (40, 40), interpolation=cv2.INTER_AREA)
cap_png = {(n, i): img(f"cap-{n}-{i}.png") for n, parts in captions.items() for i in range(len(parts))}
badges = {k: img(f"badge-{k}x.png") for k in (2, 3)}

cache = {"shop": (None, None), "panel": (None, None)}


def footage(name: str, t: float, width_px: int) -> np.ndarray | None:
    """The latest frame of a page at footage time t, scaled into the window."""
    i = bisect.bisect_right(frame_times[name], t) - 1
    if i < 0:
        return None
    index = frames[name][i][1]
    key = (index, width_px)
    if cache[name][0] != key:
        picture = cv2.imread(str(TAKE / name / f"{index:06d}.jpg"), cv2.IMREAD_COLOR)
        if name == "panel":
            picture = picture[:, : g.PANEL_W * 2]
        scale = g.HOLE_H / picture.shape[0]
        picture = cv2.resize(picture, (round(picture.shape[1] * scale), g.HOLE_H), interpolation=cv2.INTER_AREA)
        cache[name] = (key, picture)
    return cache[name][1]


def blend(dst: np.ndarray, sprite: np.ndarray, x: int, y: int, opacity: float = 1.0) -> None:
    h, w = sprite.shape[:2]
    x0, y0, x1, y1 = max(x, 0), max(y, 0), min(x + w, dst.shape[1]), min(y + h, dst.shape[0])
    if x0 >= x1 or y0 >= y1:
        return
    part = sprite[y0 - y : y1 - y, x0 - x : x1 - x].astype(np.float32)
    alpha = part[:, :, 3:4] / 255.0 * opacity
    region = dst[y0:y1, x0:x1].astype(np.float32)
    dst[y0:y1, x0:x1] = (region * (1 - alpha) + part[:, :, :3] * alpha).astype(np.uint8)


def ease(k: float) -> float:
    k = min(max(k, 0.0), 1.0)
    return k * k * (3 - 2 * k)


def cursor_at(t: float) -> tuple[float, float]:
    i = bisect.bisect_right(cursor_times, t) - 1
    if i < 0:
        return cursor_track[0][1], cursor_track[0][2]
    return cursor_track[i][1], cursor_track[i][2]


def window(ts: float) -> np.ndarray:
    """The browser window with its footage, at footage time ts."""
    page = np.full((g.HOLE_H, g.HOLE_W, 3), 255, np.uint8)
    shop = footage("shop", ts, 0)
    if shop is not None:
        w = min(shop.shape[1], g.HOLE_W)
        page[:, :w] = shop[:, :w]
    slide = ease((ts - panel_open_at) / 0.3)
    if slide > 0:
        panel = footage("panel", ts, 1)
        x = g.HOLE_W - round(g.PANEL_PX * slide)
        if panel is None or ts < panel_open_at + 0.12:
            page[:, x:] = (241, 246, 247)
        else:
            page[:, x:] = panel[:, : g.HOLE_W - x]
        page[:, max(x - 1, 0) : x] = (212, 223, 226)                      # the panel's edge
    index = bisect.bisect_right(url_times, ts) - 1
    active = bisect.bisect_right(icon_times, ts) % 2
    colour, through = chrome[(max(index, 0), active)]
    out = colour.copy()
    hole = (slice(g.HOLE_Y, g.HOLE_Y + g.HOLE_H), slice(g.HOLE_X, g.HOLE_X + g.HOLE_W))
    out[hole] += page.astype(np.float32) * through[hole]
    out = np.clip(out, 0, 255).astype(np.uint8)
    # the cursor, and a ring where it clicks
    cx, cy = cursor_at(ts)
    px, py = g.WIN_X + cx * g.S, g.WIN_Y + cy * g.S
    for clicked in clicks:
        age = ts - clicked
        if 0 <= age < 0.45:
            overlay = out.copy()
            cv2.circle(overlay, (round(px), round(py)), round(10 + 46 * age), (79, 107, 15), 3, cv2.LINE_AA)
            cv2.addWeighted(overlay, 1 - age / 0.45, out, age / 0.45, 0, out)
    blend(out, cursor_png, round(px - 7), round(py - 4))
    return out


def caption_for(t: float):
    for at, name in narration:
        length = len(voices[name]) / RATE
        if at - 0.1 <= t < at + length + 0.35:
            parts = captions[name]
            weights = np.cumsum([len(p) + 12 for p in parts]) / sum(len(p) + 12 for p in parts)
            k = (t - at) / length
            i = min(int(np.searchsorted(weights, max(k, 0), side="right")), len(parts) - 1)
            bounds = [0.0, *weights]
            local_in = (t - (at + bounds[i] * length))
            local_out = (at + bounds[i + 1] * length + (0.35 if i == len(parts) - 1 else 0)) - t
            arriving = min(1.0, max(0.0, local_in + 0.1) / 0.32)
            leaving = min(1.0, max(0.0, local_out) / 0.22)
            return (name, i), ease(min(arriving, leaving)), (1 - ease(arriving)) * 14
    return None, 0.0, 0.0


def frame(t: float) -> np.ndarray:
    intro_end, fade = INTRO, 0.45
    if t < intro_end - fade:
        out = intro_card.copy()
    elif t >= outro_at + fade:
        out = outro_card.copy()
    else:
        ts, speed, scene = source_time(min(max(t, intro_end), outro_at - 1e-3))
        out = window(ts)
        if scene[4].get("fade") and t - scene[0] < 0.35:          # a soft cut between stores
            before = window(source_time(scene[0] - 1e-3)[0])
            k = (t - scene[0]) / 0.35
            out = cv2.addWeighted(out, k, before, 1 - k, 0)
        if speed >= 1.6:
            blend(out, badges[3 if speed >= 2.6 else 2], g.OUT_W - 190, g.CAPTION_Y + 8)
        if t < intro_end:
            k = ease((t - (intro_end - fade)) / fade)
            out = cv2.addWeighted(out, k, intro_card, 1 - k, 0)
        elif t >= outro_at:
            k = ease((t - outro_at) / fade)
            out = cv2.addWeighted(outro_card, k, out, 1 - k, 0)
    key, opacity, drop = caption_for(t)
    if key and opacity > 0:
        sprite = cap_png[key]
        if t < intro_end - fade or t >= outro_at + fade:
            return out                                           # the cards carry their own words
        blend(out, sprite, 0, g.CAPTION_Y + int(round(drop)), opacity)   # it settles upward into place
    return out


# ------------------------------------------------------------------ sound
track = np.zeros(int((TOTAL + 0.5) * RATE), np.float32)
for at, name in narration:
    clip = voices[name]
    start = int(at * RATE)
    track[start : start + len(clip)] += clip[: len(track) - start]
peak = np.abs(track).max()
track = np.clip(track / peak * 0.89, -1, 1)
# The voice was recorded at 24 kHz and the music is made at 48: double the voice's
# rate by padding its spectrum, which adds samples and no sound.
said = (np.fft.irfft(np.fft.rfft(track), 2 * len(track)) * 2).astype(np.float32)
MIX_RATE = music.RATE


def level(x: np.ndarray) -> float:
    return float(20 * np.log10(np.sqrt(np.mean(np.square(x, dtype=np.float64))) + 1e-12))


def smooth(x: np.ndarray, seconds: float) -> np.ndarray:
    """A running mean over `seconds`, the same length as `x`."""
    n = int(seconds * MIX_RATE)
    total = np.cumsum(np.concatenate([np.zeros(n // 2 + 1), x, np.zeros(n - n // 2)]))
    return (total[n:] - total[:-n])[: len(x)] / n


# Where somebody is speaking: loud enough over 40 ms, widened so the music has
# stepped back before the first word and waits a moment after the last.
speaking = (np.sqrt(smooth(said.astype(np.float64) ** 2, 0.04)) > 0.012).astype(np.float64)
speaking = np.minimum(1.0, smooth(speaking, 0.7) * 6)          # hold: any speech within 0.35 s
ducked = smooth(smooth(speaking, 0.45), 0.45)                   # and no sudden moves
voice_db = level(said[speaking > 0.5])
bed = music.score(len(said) / MIX_RATE, outro_at) if script.MUSIC else np.zeros((len(said), 2), np.float32)
bed = bed[: len(said)]
if script.MUSIC:
    # Under speech the music sits MUSIC_UNDER_VOICE_DB below the voice; in the
    # pauses it comes up by MUSIC_LIFT_DB.
    gap_db = voice_db - script.MUSIC_UNDER_VOICE_DB + script.MUSIC_LIFT_DB
    bed = bed * 10 ** ((gap_db - level(bed)) / 20)
    bed = bed * (10 ** (-script.MUSIC_LIFT_DB * ducked / 20))[:, None].astype(np.float32)
    quiet = ducked < 0.05
    print(f"sound: voice {voice_db:.1f} dB; music {level(bed[speaking > 0.5]):.1f} dB under speech, "
          f"{level(bed[quiet]):.1f} dB in the {quiet.sum() / MIX_RATE:.0f} s without speech")
mixed = said[:, None] + bed
mixed = np.clip(mixed / max(1.0, np.abs(mixed).max() / 0.95), -1, 1)
sound = OUT.with_suffix(".wav")
with wave.open(str(sound), "wb") as w:
    w.setnchannels(2); w.setsampwidth(2); w.setframerate(MIX_RATE)
    w.writeframes((mixed * 32767).astype("<i2").tobytes())

if PREVIEW:
    (HERE / "preview").mkdir(exist_ok=True)
    for label, t in [("intro", 2.0)] + [(s[5], (s[0] + s[1]) / 2) for s in timeline] + [(s[5] + "-end", s[1] - 0.05) for s in timeline] + [("outro", TOTAL - 2)]:
        cv2.imwrite(str(HERE / "preview" / f"{label}.jpg"), cv2.resize(frame(t), (1280, 720), interpolation=cv2.INTER_AREA), [cv2.IMWRITE_JPEG_QUALITY, 88])
    sys.exit(0)

# --stills name=seconds,... writes the browser window alone at those moments, full size.
for arg in sys.argv:
    if arg.startswith("--stills="):
        (HERE / "stills").mkdir(exist_ok=True)
        for pair in arg.removeprefix("--stills=").split(","):
            label, at = pair.split("=")
            shot = frame(float(at))[g.WIN_Y : g.WIN_Y + g.WIN_H, g.WIN_X : g.WIN_X + g.WIN_W]
            cv2.imwrite(str(HERE / "stills" / f"{label}.png"), shot)
        sys.exit(0)

ffmpeg = imageio_ffmpeg.get_ffmpeg_exe()
# One fixed gain brings the whole soundtrack to -16 LUFS, with a limiter for the
# few peaks that would pass the ceiling. A loudness filter that adapts as it goes
# would turn the music up in every pause and undo the balance set above.
measured = subprocess.run([ffmpeg, "-hide_banner", "-i", str(sound), "-af", "loudnorm=print_format=json", "-f", "null", "-"],
                          capture_output=True, text=True).stderr
loudness = float(json.loads(measured[measured.rindex("{") : measured.rindex("}") + 1])["input_i"])
gain = -16.0 - loudness
print(f"sound: measured {loudness:.1f} LUFS, gain {gain:+.1f} dB")
if "--sound-only" in sys.argv:
    subprocess.run([ffmpeg, "-y", "-loglevel", "error", "-i", str(sound), "-af", f"volume={gain:.2f}dB,alimiter=limit=0.84:level=false",
                    "-ar", "48000", str(OUT.with_suffix(".mix.wav"))], check=True)
    print("wrote", OUT.with_suffix(".mix.wav"))
    sys.exit(0)
encoder = subprocess.Popen(
    [ffmpeg, "-y", "-loglevel", "error", "-f", "rawvideo", "-pix_fmt", "bgr24", "-s", f"{g.OUT_W}x{g.OUT_H}", "-r", str(FPS), "-i", "-",
     "-i", str(sound), "-c:v", "libx264", "-preset", "slow", "-crf", "19", "-pix_fmt", "yuv420p", "-r", str(FPS),
     "-af", f"volume={gain:.2f}dB,alimiter=limit=0.84:level=false", "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-movflags", "+faststart", "-shortest", str(OUT)],
    stdin=subprocess.PIPE,
)
total_frames = int(TOTAL * FPS)
for n in range(total_frames):
    encoder.stdin.write(frame(n / FPS).tobytes())
    if n % 300 == 0:
        print(f"  {n}/{total_frames}", flush=True)
encoder.stdin.close()
encoder.wait()
print("wrote", OUT, round(OUT.stat().st_size / 1e6, 1), "MB")
