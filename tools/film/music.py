"""The film's music, written out in code so that it is the project's own.

A slow bed in C major at about 86 beats a minute: soft held chords, a quiet
electric-piano figure over them and a low root note under them, in a room.
It is built to sit under a voice, so nothing in it moves fast or sits where
speech does for long. `score()` returns stereo samples at 48 kHz.

    python music.py out.wav [seconds]      # write it on its own, to listen
"""
import sys
import wave

import numpy as np

RATE = 48000
TAU = 2 * np.pi

# Each chord: the low root, four held notes, and the notes the piano may pick (MIDI numbers).
CHORDS = {
    "C": {"bass": 36, "pad": [52, 55, 59, 62], "bell": [67, 71, 74, 76, 79]},   # Cmaj9
    "Am": {"bass": 33, "pad": [52, 55, 60, 64], "bell": [64, 67, 71, 72, 76]},  # Am9
    "F": {"bass": 41, "pad": [53, 57, 60, 64], "bell": [65, 69, 72, 76, 79]},   # Fmaj7
    "G": {"bass": 43, "pad": [50, 55, 57, 62], "bell": [67, 69, 71, 74, 76]},   # Gsus2, the third on top
}
PROGRESSION = ["C", "Am", "F", "G"] * 3 + ["C", "Am", "F"]   # then a last C under the end card

# Where the piano plays inside a chord: (eighth-note slot of 16, which of its notes).
FIGURES = [
    [(0, 0), (3, 2), (6, 1), (8, 3), (11, 2), (14, 4)],
    [(0, 1), (2, 3), (6, 2), (9, 4), (12, 3), (14, 1)],
]
OPENING = [(4, 2), (10, 3)]                                   # the first chord is nearly bare
ENDING = [(0, 0), (2, 1), (4, 2), (6, 3), (8, 4)]             # a slow climb, then one high note


def hz(midi: float) -> float:
    return 440.0 * 2 ** ((midi - 69) / 12)


def add(buf: np.ndarray, at: float, left: np.ndarray, right: np.ndarray) -> None:
    start = int(at * RATE)
    if start >= len(buf):
        return
    n = min(len(left), len(buf) - start)
    buf[start : start + n, 0] += left[:n]
    buf[start : start + n, 1] += right[:n]


def pad(buf: np.ndarray, at: float, length: float, midi: int, rng: np.random.Generator, gain: float) -> None:
    """A held note that swells in and out, two slightly detuned voices, one a side."""
    attack, release = 1.6, 2.6
    n = int((length + release) * RATE)
    t = np.arange(n) / RATE
    env = np.ones(n)
    a, r = int(attack * RATE), int(release * RATE)
    env[:a] = 0.5 - 0.5 * np.cos(np.pi * np.arange(a) / a)
    env[-r:] *= 0.5 + 0.5 * np.cos(np.pi * np.arange(r) / r)
    sides = []
    for cents in (-5.0, 5.0):
        f = hz(midi) * 2 ** (cents / 1200)
        phase = rng.uniform(0, TAU)
        tone = np.sin(TAU * f * t + phase) + 0.26 * np.sin(TAU * 2 * f * t + 1.7 * phase) + 0.09 * np.sin(TAU * 3 * f * t)
        breath = 1 + 0.12 * np.sin(TAU * 0.17 * t + rng.uniform(0, TAU))
        sides.append(gain * env * breath * tone)
    # Each side hears both voices, one louder: wide on headphones, and still
    # whole when a phone folds the two sides into one.
    add(buf, at, 0.8 * sides[0] + 0.45 * sides[1], 0.45 * sides[0] + 0.8 * sides[1])


def bell(buf: np.ndarray, at: float, midi: int, velocity: float, pan: float, gain: float = 0.22) -> None:
    """An electric-piano note: a sine bent by itself at the start, ringing out plain."""
    f = hz(midi)
    ring = 1.15 * (440 / f) ** 0.3                              # high notes die sooner
    n = int(min(4.0, ring * 5) * RATE)
    t = np.arange(n) / RATE
    bend = 1.7 * velocity * np.exp(-t / 0.20) + 0.38         # a harder touch is a brighter note
    body = np.sin(TAU * f * t + bend * np.sin(TAU * f * t))
    tine = 0.16 * np.sin(TAU * 3 * f * t) * np.exp(-t / 0.28) + 0.06 * np.sin(TAU * 5 * f * t) * np.exp(-t / 0.09)
    env = gain * velocity * (1 - np.exp(-t / 0.003)) * np.exp(-t / ring)
    note = env * (body + tine)
    angle = (0.5 + 0.5 * pan) * np.pi / 2
    add(buf, at, note * np.cos(angle), note * np.sin(angle))


def bass(buf: np.ndarray, at: float, length: float, midi: int, gain: float) -> None:
    n = int((length + 0.6) * RATE)
    t = np.arange(n) / RATE
    f = hz(midi)
    tone = np.sin(TAU * f * t) + 0.38 * np.sin(TAU * 2 * f * t) + 0.10 * np.sin(TAU * 3 * f * t)
    env = (1 - np.exp(-t / 0.06)) * np.exp(-t / (length * 0.62))
    note = gain * env * tone
    add(buf, at, note, note)


def room(dry: np.ndarray, wet: np.ndarray, rng: np.random.Generator) -> np.ndarray:
    """Puts `wet` in a room, adds it to `dry`, and rounds off the top and the very bottom."""
    n_ir = int(2.8 * RATE)
    t = np.arange(n_ir) / RATE
    size = 1 << int(np.ceil(np.log2(len(dry) + n_ir)))
    freqs = np.fft.rfftfreq(size, 1 / RATE)
    tone = 1 / np.sqrt(1 + (freqs / 7500.0) ** 2) * (freqs / np.sqrt(freqs**2 + 32.0**2))
    out = np.empty_like(dry)
    for ch in range(2):
        tail = rng.standard_normal(n_ir) * np.exp(-t / 0.36)
        tail = np.convolve(tail, np.ones(10) / 10, mode="same")          # a darker room
        tail[: int(0.018 * RATE)] = 0                                    # a moment before it answers
        tail /= np.sqrt((tail**2).sum())
        spectrum = np.fft.rfft(dry[:, ch], size) + np.fft.rfft(wet[:, ch], size) * np.fft.rfft(tail, size) * 0.55
        out[:, ch] = np.fft.irfft(spectrum * tone, size)[: len(dry)]
    return out


def score(total: float, outro_at: float) -> np.ndarray:
    """`total` seconds of music whose last chord arrives at `outro_at`. Stereo, peak 1.0."""
    rng = np.random.default_rng(7)
    n = int(total * RATE)
    held = np.zeros((n, 2))       # chords and bass: mostly dry
    struck = np.zeros((n, 2))     # the piano: goes to the room too
    span = outro_at / len(PROGRESSION)
    slot = span / 16
    for i, name in enumerate(PROGRESSION + ["C"]):
        chord = CHORDS[name]
        at = i * span
        last = i == len(PROGRESSION)
        length = (total - at) if last else span
        for midi in chord["pad"]:
            pad(held, at, length, midi, rng, 0.034)
        bass(held, at, min(length, span * 1.6), chord["bass"], 0.060)
        figure = ENDING if last else OPENING if i == 0 else FIGURES[i % 2]
        for k, (step, pick) in enumerate(figure):
            velocity = rng.uniform(0.52, 0.80) * (0.75 if i == 0 else 1.0)
            when = at + step * slot + rng.uniform(-0.006, 0.006)
            bell(struck, max(0.0, when), chord["bell"][pick], velocity, pan=0.45 * (-1) ** (k + i))
        if last:
            bell(struck, at + 12 * slot, 84, 0.5, pan=0.0)
    mix = room(held + struck, 0.55 * held + struck, rng)
    fade_in, fade_out = int(1.2 * RATE), int(3.6 * RATE)
    mix[:fade_in] *= (np.arange(fade_in) / fade_in)[:, None] ** 2
    mix[-fade_out:] *= (0.5 + 0.5 * np.cos(np.pi * np.arange(fade_out) / fade_out))[:, None]
    return (mix / np.abs(mix).max()).astype(np.float32)


def write(path: str, samples: np.ndarray) -> None:
    with wave.open(path, "wb") as w:
        w.setnchannels(samples.shape[1])
        w.setsampwidth(2)
        w.setframerate(RATE)
        w.writeframes((np.clip(samples, -1, 1) * 32767).astype("<i2").tobytes())


if __name__ == "__main__":
    seconds = float(sys.argv[2]) if len(sys.argv) > 2 else 90.2
    write(sys.argv[1], score(seconds, seconds - 6.4) * 0.5)
