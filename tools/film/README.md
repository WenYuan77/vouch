# The demo film

`frontend/public/media/vouch-demo.mp4` and its Chinese cut, `vouch-demo.zh.mp4`, are produced by these scripts. Run them from `backend/`, so the project's own settings supply the API key.

```bash
# 1. A build of the extension that talks to a local server, and that server running
cd frontend && VITE_API_BASE=http://127.0.0.1:8010 npm run build:extension
cd backend && uv run uvicorn app.main:app --port 8010

# 2. Film a take on the two stores (writes tools/film/takes/<name>/)
uv run --with playwright python ../tools/film/record.py take1

# 3. Speak the narration and check each clip by transcribing it back (about $0.02)
uv run python ../tools/film/tts.py        # English, into voice/
uv run python ../tools/film/tts.py zh     # Chinese, into voice-zh/

# 4. Draw the cards, the browser window and the captions; the address goes on the end card
uv run --with playwright python ../tools/film/assets.py https://your-site take1
uv run --with playwright python ../tools/film/assets.py https://your-site take1 zh

# 5. Cut the film
uv run --with opencv-python-headless --with imageio-ffmpeg --with numpy \
  python ../tools/film/compose.py take1 ../tools/film/film.en.mp4
uv run --with opencv-python-headless --with imageio-ffmpeg --with numpy \
  python ../tools/film/compose.py take1 ../tools/film/film.zh.mp4 --lang=zh
```

Both languages are cut from the same take. The scenes follow the narration, so the Chinese film runs a few seconds longer than the English one.

`compose.py <take> <out> --preview` writes one frame per scene instead of the film, and `--stills=name=seconds,...` writes the browser window alone at those moments, which is where the store listing's screenshots come from.

| File | What it does |
|---|---|
| `script.py` | The narration in both languages, the voice, and the cut: which stretch of the take each line covers. Words between `*` are the ones a caption sets in green |
| `record.py` | Drives the extension on real stores and records the page and the panel separately, with one clock |
| `tts.py` | Text to speech, then speech back to text as a check. A line that comes back wrong is spoken again, up to five times, and the closest take is kept |
| `assets.py` | Everything that is not footage, rendered from HTML with the site's fonts |
| `music.py` | The music, synthesised in code: held chords, an electric-piano figure and a low root note. `python music.py out.wav` writes it alone |
| `compose.py` | Lays footage, window, cursor and captions together, and mixes the narration over the music, which steps back while somebody is speaking |
| `voice/`, `voice-zh/` | The narration clips used in the published films |

Takes are large and are not kept in the repository. The stores in a take are real, so a new take shows whatever those stores sell that day, and the answer that has a claim removed does not happen on every run: `record.py` asks that question up to five times and keeps the first run where it does.
