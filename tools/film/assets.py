"""Draws everything in the film that is not footage: the title cards, the browser
window around the footage, the captions and the cursor. All rendered from HTML
with the site's own fonts and colours."""
import asyncio, html, json, re, sys
from pathlib import Path
from playwright.async_api import async_playwright

import geom as g
import script

HERE = Path(__file__).resolve().parent
LANG = sys.argv[3] if len(sys.argv) > 3 else "en"
OUT = HERE / "assets" / LANG
OUT.mkdir(parents=True, exist_ok=True)
CARD = script.CARDS[LANG]
FONTS = (HERE.parents[1] / "frontend" / "node_modules").as_uri()
SITE = sys.argv[1] if len(sys.argv) > 1 else ""

# Chinese is set in the site's own Chinese serif; its stylesheet must come first.
CJK = f'@import url("{FONTS}/@fontsource/noto-serif-sc/chinese-simplified-400.css");\n@import url("{FONTS}/@fontsource/noto-serif-sc/chinese-simplified-500.css");' if LANG == "zh" else ""
BASE = f"""{CJK}
@font-face {{ font-family: "Instrument Serif"; src: url("{FONTS}/@fontsource/instrument-serif/files/instrument-serif-latin-400-normal.woff2"); }}
@font-face {{ font-family: "Instrument Serif"; font-style: italic; src: url("{FONTS}/@fontsource/instrument-serif/files/instrument-serif-latin-400-italic.woff2"); }}
@font-face {{ font-family: "Inter"; font-weight: 100 900; src: url("{FONTS}/@fontsource-variable/inter/files/inter-latin-wght-normal.woff2"); }}
@font-face {{ font-family: "JetBrains Mono"; font-weight: 100 800; src: url("{FONTS}/@fontsource-variable/jetbrains-mono/files/jetbrains-mono-latin-wght-normal.woff2"); }}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{ width: {g.OUT_W}px; height: {g.OUT_H}px; overflow: hidden; }}
body {{ font-family: "Inter", "PingFang SC", sans-serif; color: #111614; -webkit-font-smoothing: antialiased; }}
.serif {{ font-family: "Instrument Serif", "Noto Serif SC", "Songti SC", serif; font-weight: 400; }}
.mono {{ font-family: "JetBrains Mono", "PingFang SC", monospace; }}
em {{ font-style: {"normal" if LANG == "zh" else "italic"}; }}
.soft {{ color: #9db5aa; }}
"""
MARK = '<svg width="{s}" height="{s}" viewBox="0 0 32 32"><rect width="32" height="32" rx="9" fill="{fill}"/><path d="M8.5 16.5l5 5 10-11" fill="none" stroke="{stroke}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
DOTS = "radial-gradient(circle at 1px 1px, rgba(17,22,20,0.07) 1.2px, transparent 0) 0 0 / 22px 22px, linear-gradient(160deg, #eef1ea, #e6e9df)"


def card(body: str, dark: bool = False) -> str:
    bg = "#0e2a22" if dark else DOTS
    return f"<style>{BASE} body {{ background: {bg}; display: grid; place-items: center; }}</style>{body}"


def intro() -> str:
    return card(f"""<style>.tag em {{ color: #0f6b4f; }}</style>
    <div style="text-align:center">
      <div style="display:inline-flex;align-items:center;gap:22px">{MARK.format(s=92, fill="#0e2a22", stroke="#f7f6f1")}
        <span class="serif" style="font-size:112px;letter-spacing:-0.01em;line-height:1">Vouch</span></div>
      <h1 class="serif tag" style="margin-top:44px;font-size:{68 if LANG == "zh" else 76}px;line-height:{1.2 if LANG == "zh" else 1.05};letter-spacing:-0.015em">{CARD["tagline"]}</h1>
      <p class="mono" style="margin-top:44px;font-size:21px;letter-spacing:0.09em;text-transform:uppercase;color:#0f6b4f">{CARD["kicker"]}</p>
    </div>""")


def outro() -> str:
    points = CARD["points"]
    items = "".join(f'<li style="display:flex;align-items:center;gap:14px"><span style="width:30px;height:30px;border-radius:50%;background:#15382e;display:grid;place-items:center;color:#9fe3c4;font-size:17px">&#10003;</span>{p}</li>' for p in points)
    site = f'<p class="mono" style="margin-top:46px;font-size:26px;color:#e9f1ec">{html.escape(SITE)}</p>' if SITE else ""
    return card(f"""
    <div style="text-align:center;color:#e9f1ec">
      <div style="display:flex;justify-content:center;align-items:center;gap:22px">{MARK.format(s=84, fill="#e9f1ec", stroke="#0e2a22")}
        <span class="serif" style="font-size:104px;line-height:1">{CARD["name"]}</span></div>
      <ul style="list-style:none;margin-top:56px;display:flex;justify-content:center;gap:44px;font-size:25px;color:#c9d8d0">{items}</ul>
      {site}
      <p style="margin:{'56' if SITE else '72'}px auto 0;max-width:900px;font-size:17px;line-height:1.5;color:#7d968b;text-wrap:balance">{CARD["note"]}</p>
    </div>""", dark=True)


ICONS = {
    "back": '<path d="M15 6l-6 6 6 6" />', "fwd": '<path d="M9 6l6 6-6 6" />',
    "reload": '<path d="M20 11a8 8 0 1 0-2.3 5.7M20 4v7h-7" />',
    "lock": '<rect x="6" y="11" width="12" height="9" rx="2"/><path d="M9 11V8a3 3 0 0 1 6 0v3"/>',
    "star": '<path d="M12 4l2.5 5.2 5.7.8-4.1 4 1 5.7L12 17l-5.1 2.7 1-5.7-4.1-4 5.7-.8z"/>',
    "puzzle": '<path d="M10 4h4v3a2 2 0 1 0 4 0h2v5h-2a2 2 0 1 0 0 4h2v4h-5v-2a2 2 0 1 0-4 0v2H6v-5H4a2 2 0 1 1 0-4h2V7h4z"/>',
    "dots": '<circle cx="12" cy="5" r="1.4"/><circle cx="12" cy="12" r="1.4"/><circle cx="12" cy="19" r="1.4"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>', "x": '<path d="M7 7l10 10M17 7L7 17"/>',
}


def icon(name: str, size: int = 17, color: str = "#5f6368") -> str:
    return f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" stroke="{color}" stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round">{ICONS[name]}</svg>'


def chrome(url: str, title: str, active: bool, hole: str) -> str:
    """The browser window. `hole` is the colour of the page area: it is rendered once
    black and once white, and the difference tells the compositor where footage shows."""
    host, _, path = url.partition("/")
    ix, iy = g.W - 122, 62                       # must match where record.py clicks
    ring = "background:#dfeee6;box-shadow:0 0 0 1.5px #0f6b4f;" if active else ""
    return f"""<style>{BASE}
      body {{ background: {DOTS}; }}
      .win {{ position:absolute; left:{g.WIN_X}px; top:{g.WIN_Y}px; width:{g.W}px; height:{g.CHROME_H + g.H}px; transform:scale({g.S}); transform-origin:0 0;
              border-radius:13px; overflow:hidden; background:{hole}; box-shadow:0 0 0 1px rgba(17,22,20,.16), 0 24px 60px -18px rgba(17,22,20,.38); }}
      .tabs {{ height:40px; background:#dee1e6; display:flex; align-items:flex-end; padding-left:84px; position:relative; }}
      .lights {{ position:absolute; left:16px; top:14px; display:flex; gap:8px; }}
      .lights i {{ width:12px; height:12px; border-radius:50%; display:block; }}
      .tab {{ height:32px; width:280px; background:#fff; border-radius:10px 10px 0 0; display:flex; align-items:center; gap:9px; padding:0 12px; font-size:12.5px; color:#3c4043; }}
      .tab span {{ flex:1; white-space:nowrap; overflow:hidden; text-overflow:ellipsis; }}
      .fav {{ width:16px; height:16px; border-radius:4px; background:#c8ccd1; flex:none; }}
      .bar {{ height:44px; background:#fff; border-bottom:1px solid #e3e5e8; display:flex; align-items:center; gap:14px; padding:0 14px; position:relative; }}
      .url {{ position:absolute; left:112px; right:176px; top:7px; height:30px; border-radius:15px; background:#f1f3f4; display:flex; align-items:center; gap:9px; padding:0 14px; font-size:13.5px; color:#202124; white-space:nowrap; overflow:hidden; }}
      .url em {{ font-style:normal; color:#6b7075; overflow:hidden; text-overflow:ellipsis; }}
      .ext {{ position:absolute; left:{ix - 15}px; top:{iy - 40 - 15}px; width:30px; height:30px; border-radius:8px; display:grid; place-items:center; {ring} }}
      .right {{ position:absolute; right:14px; top:0; height:44px; display:flex; align-items:center; gap:13px; }}
      .me {{ width:24px; height:24px; border-radius:50%; background:#b9c6d3; }}
    </style>
    <div class="win">
      <div class="tabs"><div class="lights"><i style="background:#ff5f57"></i><i style="background:#febc2e"></i><i style="background:#28c840"></i></div>
        <div class="tab"><i class="fav"></i><span>{html.escape(title)}</span>{icon("x", 13)}</div>
        <div style="padding:0 0 8px 12px">{icon("plus", 15)}</div></div>
      <div class="bar">{icon("back", 18)}{icon("fwd", 18, "#b6bac0")}{icon("reload", 16)}
        <div class="url">{icon("lock", 13)}<span>{html.escape(host)}<em>/{html.escape(path)}</em></span><span style="flex:1"></span>{icon("star", 15)}</div>
        <div class="ext">{MARK.format(s=19, fill="#0e2a22", stroke="#f7f6f1")}</div>
        <div class="right">{icon("puzzle", 17)}<i class="me"></i>{icon("dots", 17)}</div>
      </div>
    </div>"""


def caption(text: str) -> str:
    """One sentence of narration, set like the site's headlines: the serif, with the
    words that matter in green. It sits a little above the middle of its strip, to
    stay clear of a player's controls."""
    words = re.sub(r"\*(.+?)\*", r"<em>\1</em>", html.escape(text))
    size, tracking = (41, "0.01em") if LANG == "zh" else (47, "-0.012em")
    return f"""<style>{BASE} html, body {{ height:{g.CAPTION_H}px; background:transparent; }}
      p {{ position:absolute; left:110px; right:110px; top:45%; transform:translateY(-50%); text-align:center;
           font-family:"Instrument Serif","Noto Serif SC","Songti SC",serif; font-size:{size}px; line-height:1.16;
           letter-spacing:{tracking}; color:#111614; text-wrap:balance; }}
      em {{ color:#0f6b4f; }}
    </style><p>{words}</p>"""


def badge(text: str) -> str:
    return f"""<style>{BASE} html, body {{ width:150px; height:52px; background:transparent; }}
      p {{ position:absolute; inset:6px; border-radius:20px; background:#0e2a22; color:#e9f1ec; display:flex; align-items:center; justify-content:center; gap:8px; font-family:"JetBrains Mono"; font-size:19px; font-weight:600; }}
    </style><p>&#9654;&#9654; {html.escape(text)}</p>"""


CURSOR = """<style>html,body{margin:0;background:transparent;width:56px;height:56px}</style>
<svg width="56" height="56" viewBox="0 0 28 28"><path d="M5 3l15.5 11.2-7 1.1 4.2 8.1-3.2 1.6-4.2-8.2-5.3 4.9z" fill="#111614" stroke="#fff" stroke-width="1.7" stroke-linejoin="round"/></svg>"""


def sentences(text: str) -> list[str]:
    return [part.strip() for part in re.split(r"(?<=[.?!])\s+|(?<=[。？！])", text) if part.strip()]


async def main() -> None:
    take = json.loads((HERE / "takes" / sys.argv[2] / "events.json").read_text()) if len(sys.argv) > 2 else None
    urls = [(e["text"], e["title"]) for e in take["events"] if e["type"] == "url"] if take else []
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chromium")
        page = await browser.new_page(viewport={"width": g.OUT_W, "height": g.OUT_H})

        async def shoot(markup: str, name: str, clear: bool = False, size: tuple[int, int] | None = None) -> None:
            if size:
                await page.set_viewport_size({"width": size[0], "height": size[1]})
            # Loaded from a file, not set_content: a blank page may not read local fonts.
            sheet = OUT / ".page.html"
            sheet.write_text(f"<!doctype html><meta charset=utf-8>{markup}")
            await page.goto(sheet.as_uri(), wait_until="load")
            await page.evaluate("document.fonts.ready")
            await page.screenshot(path=str(OUT / name), omit_background=clear)
            if size:
                await page.set_viewport_size({"width": g.OUT_W, "height": g.OUT_H})

        await shoot(intro(), "intro.png")
        await shoot(outro(), "outro.png")
        for index, (url, title) in enumerate(urls):
            for active in (False, True):
                for hole, tag in (("#000", "a"), ("#fff", "b")):
                    await shoot(chrome(url, title, active, hole), f"chrome-{index}-{int(active)}-{tag}.png")
        captions = {}
        for name, text in script.LINES[LANG].items():
            parts = sentences(text)
            captions[name] = [part.replace("*", "") for part in parts]
            for i, part in enumerate(parts):
                await shoot(caption(part), f"cap-{name}-{i}.png", clear=True, size=(g.OUT_W, g.CAPTION_H))
        (OUT / "captions.json").write_text(json.dumps(captions, ensure_ascii=False, indent=1))
        for speed in ("2x", "3x"):
            await shoot(badge(speed), f"badge-{speed}.png", clear=True, size=(150, 52))
        await shoot(CURSOR, "cursor.png", clear=True, size=(56, 56))
        await browser.close()
    print("assets:", len(list(OUT.glob("*.png"))), "images")


asyncio.run(main())
