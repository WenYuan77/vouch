"""Speak the narration with OpenAI's text-to-speech, then transcribe each clip back as a check.
Run from the backend folder so the project's own settings supply the key; the key is never printed.

    python ../tools/film/tts.py [en|zh] [line ...]     # named lines are spoken again; others only if missing
"""
import difflib, json, os, re, sys, wave
from pathlib import Path

sys.path.insert(0, os.getcwd())
sys.path.insert(0, str(Path(__file__).resolve().parent))
import app.config  # noqa: E402,F401  (exports the key from backend/.env into the environment)
from openai import OpenAI  # noqa: E402

import script  # noqa: E402

args = sys.argv[1:]
LANG = args.pop(0) if args and args[0] in script.LINES else "en"
OUT = Path(__file__).resolve().parent / ("voice" if LANG == "en" else f"voice-{LANG}")
OUT.mkdir(exist_ok=True)
client = OpenAI()
only = set(args)
TRIES = 5


def plain(text: str) -> str:
    """Letters and digits only, so punctuation and spacing do not count as differences."""
    return re.sub(r"[\W_]+", "", text.lower().replace("’", "'"))


def hear(path: Path) -> str:
    extra = {"prompt": "以下是简体中文普通话。"} if LANG == "zh" else {}
    with path.open("rb") as handle:
        return client.audio.transcriptions.create(model="gpt-4o-mini-transcribe", file=handle, language=LANG, **extra).text


def closeness(text: str, heard: str) -> float:
    return difflib.SequenceMatcher(None, plain(text), plain(heard).replace("voucher", "vouch")).ratio()


report = {}
for name, text in script.spoken(LANG).items():
    path = OUT / f"{name}.wav"
    if not ((only and name not in only) or (not only and path.exists())):
        # The voice does not read a line the same way twice. Keep the take that
        # comes back closest to the script, and stop early at a clean one.
        best = -1.0
        for attempt in range(TRIES):
            trial = OUT / f".{name}.try.wav"
            with client.audio.speech.with_streaming_response.create(
                model="gpt-4o-mini-tts", voice=script.VOICE, input=text, instructions=script.DELIVERY[LANG], response_format="wav"
            ) as response:
                response.stream_to_file(trial)
            score = closeness(text, hear(trial))
            if score > best:
                best = score
                trial.replace(path)
            trial.unlink(missing_ok=True)
            if best >= 0.95:
                break
    heard = hear(path)
    data = path.read_bytes()
    # A streamed WAV may carry a placeholder length; measure from the bytes themselves.
    with wave.open(str(path), "rb") as w:
        rate, width, channels = w.getframerate(), w.getsampwidth(), w.getnchannels()
    seconds = (len(data) - 44) / (rate * width * channels)
    score = closeness(text, heard)
    report[name] = {"seconds": round(seconds, 2), "rate": rate, "channels": channels, "heard": heard, "closeness": round(score, 3)}
    print(f"{name:8s} {seconds:5.2f}s  {score:.2f}  {heard}")
(OUT / "report.json").write_text(json.dumps(report, ensure_ascii=False, indent=1))
print("total", round(sum(r["seconds"] for r in report.values()), 1), "s; least close:", min(r["closeness"] for r in report.values()))
