"""Speak the narration with OpenAI's text-to-speech, then transcribe each clip back as a check.
Run from the backend folder so the project's own settings supply the key; the key is never printed."""
import json, os, sys, wave
from pathlib import Path

sys.path.insert(0, os.getcwd())
sys.path.insert(0, str(Path(__file__).parent))
import app.config  # noqa: E402,F401  (exports the key from backend/.env into the environment)
from openai import OpenAI  # noqa: E402

import script  # noqa: E402

OUT = Path(__file__).parent / "voice"
OUT.mkdir(exist_ok=True)
client = OpenAI()
only = set(sys.argv[1:])
report = {}
for name, text in script.NARRATION.items():
    path = OUT / f"{name}.wav"
    if (only and name not in only) or (not only and path.exists()):
        pass
    else:
        with client.audio.speech.with_streaming_response.create(
            model="gpt-4o-mini-tts", voice=script.VOICE, input=text, instructions=script.DELIVERY, response_format="wav"
        ) as response:
            response.stream_to_file(path)
    with path.open("rb") as handle:
        heard = client.audio.transcriptions.create(model="gpt-4o-mini-transcribe", file=handle).text
    data = path.read_bytes()
    # A streamed WAV may carry a placeholder length; measure from the bytes themselves.
    with wave.open(str(path), "rb") as w:
        rate, width, channels = w.getframerate(), w.getsampwidth(), w.getnchannels()
    seconds = (len(data) - 44) / (rate * width * channels)
    report[name] = {"seconds": round(seconds, 2), "rate": rate, "channels": channels, "heard": heard, "match": heard.strip().lower().replace("’", "'") == text.lower()}
    print(f"{name:8s} {seconds:5.2f}s  {heard}")
(OUT / "report.json").write_text(json.dumps(report, indent=1))
print("total", round(sum(r["seconds"] for r in report.values()), 1), "s")
