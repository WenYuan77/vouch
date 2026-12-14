"""Draws the Chrome Web Store images: five 1280x800 screenshots, the 440x280 tile
and the 1400x560 marquee, plus the picture shown when the site is shared. The browser shots inside them are stills cut from the
demo film's take (tools/film/compose.py --stills=...), so they show real answers.

    uv run --with playwright --with pillow python tools/store/render.py
"""
import asyncio
import html
from pathlib import Path

from PIL import Image
from playwright.async_api import async_playwright

HERE = Path(__file__).parent
ROOT = HERE.parents[1]
STILLS = ROOT / "tools" / "film" / "stills"
OUT = ROOT / "store"
FONTS = (ROOT / "frontend" / "node_modules").as_uri()

BASE = f"""
@font-face {{ font-family: "Instrument Serif"; src: url("{FONTS}/@fontsource/instrument-serif/files/instrument-serif-latin-400-normal.woff2"); }}
@font-face {{ font-family: "Instrument Serif"; font-style: italic; src: url("{FONTS}/@fontsource/instrument-serif/files/instrument-serif-latin-400-italic.woff2"); }}
@font-face {{ font-family: "Inter"; font-weight: 100 900; src: url("{FONTS}/@fontsource-variable/inter/files/inter-latin-wght-normal.woff2"); }}
@font-face {{ font-family: "JetBrains Mono"; font-weight: 100 800; src: url("{FONTS}/@fontsource-variable/jetbrains-mono/files/jetbrains-mono-latin-wght-normal.woff2"); }}
* {{ box-sizing: border-box; margin: 0; padding: 0; }}
html, body {{ overflow: hidden; }}
body {{ font-family: "Inter", sans-serif; color: #111614; -webkit-font-smoothing: antialiased; }}
.serif {{ font-family: "Instrument Serif", serif; font-weight: 400; }}
.mono {{ font-family: "JetBrains Mono", monospace; }}
em {{ font-style: italic; color: #0f6b4f; }}
.dark em {{ color: #9fe3c4; }}
"""
DOTS = "radial-gradient(circle at 1px 1px, rgba(17,22,20,0.07) 1.2px, transparent 0) 0 0 / 22px 22px, linear-gradient(160deg, #eef1ea, #e6e9df)"
MARK = '<svg width="{s}" height="{s}" viewBox="0 0 32 32"><rect width="32" height="32" rx="9" fill="{fill}"/><path d="M8.5 16.5l5 5 10-11" fill="none" stroke="{stroke}" stroke-width="3.2" stroke-linecap="round" stroke-linejoin="round"/></svg>'
NOTE = "Shown on a real store. Vouch is independent and not affiliated with the stores it reads."


def shot(title: str, still: str, eyebrow: str) -> str:
    """A headline over the browser window."""
    return f"""<style>{BASE} body {{ width: 1280px; height: 800px; background: {DOTS}; }}</style>
    <div style="padding:40px 56px 0;display:flex;align-items:flex-end;justify-content:space-between;gap:40px;height:176px">
      <div>
        <p class="mono" style="font-size:13px;letter-spacing:0.12em;text-transform:uppercase;color:#0f6b4f">{eyebrow}</p>
        <h1 class="serif" style="margin-top:10px;font-size:50px;line-height:1.04;letter-spacing:-0.015em">{title}</h1>
      </div>
      <div style="display:flex;align-items:center;gap:10px;padding-bottom:8px">{MARK.format(s=30, fill="#0e2a22", stroke="#f7f6f1")}
        <span class="serif" style="font-size:34px;line-height:1">Vouch</span></div>
    </div>
    <img src="{(STILLS / still).as_uri()}" style="display:block;margin:26px auto 0;width:1168px;border-radius:12px;
      box-shadow:0 2px 4px rgba(17,22,20,0.06),0 30px 60px -26px rgba(17,22,20,0.4);outline:1px solid rgba(17,22,20,0.12)">
    <p style="position:absolute;left:0;right:0;bottom:9px;text-align:center;font-size:11.5px;color:#767e79">{NOTE}</p>"""


def promise() -> str:
    rows = [
        ("The page you are on", "Never read. Vouch has no permission that would allow it."),
        ("Which site you are on", "Only at the moment you click the Vouch icon, and only that tab."),
        ("Your cart, account and other tabs", "Out of reach, by the same two permissions."),
        ("What you ask", "Sent to answer you. The text is cleared after 30 days."),
    ]
    items = "".join(
        f"""<li style="display:grid;grid-template-columns:30px 1fr;gap:16px;padding:19px 0;border-top:1px solid #1f4a3d">
        <span style="width:28px;height:28px;border-radius:50%;background:#15382e;display:grid;place-items:center;color:#9fe3c4;font-size:15px">&#10003;</span>
        <div><p style="font-size:20px;font-weight:600;color:#e9f1ec">{html.escape(a)}</p>
        <p style="margin-top:5px;font-size:16.5px;line-height:1.45;color:#9db5aa">{html.escape(b)}</p></div></li>"""
        for a, b in rows
    )
    return f"""<style>{BASE} body {{ width: 1280px; height: 800px; background: #0e2a22; }}</style>
    <div class="dark" style="display:grid;grid-template-columns:1.05fr 1fr;gap:64px;align-items:center;height:800px;padding:0 84px">
      <div>
        <div style="display:flex;align-items:center;gap:12px">{MARK.format(s=34, fill="#e9f1ec", stroke="#0e2a22")}
          <span class="serif" style="font-size:38px;line-height:1;color:#e9f1ec">Vouch</span></div>
        <h1 class="serif" style="margin-top:40px;font-size:58px;line-height:1.04;letter-spacing:-0.015em;color:#e9f1ec;white-space:nowrap">Two permissions.<br><em>Neither can read a page.</em></h1>
        <p style="margin-top:28px;font-size:19px;line-height:1.5;color:#9db5aa;max-width:440px">Vouch answers from the catalog and policies a store already publishes to every visitor. It does not need your browsing to do that.</p>
        <p class="mono" style="margin-top:34px;font-size:14px;letter-spacing:0.1em;color:#9fe3c4">sidePanel &nbsp;·&nbsp; activeTab</p>
      </div>
      <ul style="list-style:none;border-bottom:1px solid #1f4a3d">{items}</ul>
    </div>"""


def tile() -> str:
    return f"""<style>{BASE} body {{ width: 440px; height: 280px; background: #0e2a22; display: grid; place-items: center; }}</style>
    <div class="dark" style="text-align:center">
      <div style="display:inline-flex;align-items:center;gap:13px">{MARK.format(s=50, fill="#e9f1ec", stroke="#0e2a22")}
        <span class="serif" style="font-size:66px;line-height:1;color:#e9f1ec">Vouch</span></div>
      <p class="serif" style="margin-top:22px;font-size:29px;line-height:1.1;color:#e9f1ec">The shopping assistant<br>that <em>shows its receipts</em></p>
    </div>"""


def marquee() -> str:
    return f"""<style>{BASE} body {{ width: 1400px; height: 560px; background: #0e2a22; }}</style>
    <div class="dark" style="display:grid;grid-template-columns:590px 1fr;height:560px;align-items:center">
      <div style="padding-left:84px">
        <div style="display:flex;align-items:center;gap:14px">{MARK.format(s=46, fill="#e9f1ec", stroke="#0e2a22")}
          <span class="serif" style="font-size:56px;line-height:1;color:#e9f1ec">Vouch</span></div>
        <h1 class="serif" style="margin-top:34px;font-size:54px;line-height:1.04;letter-spacing:-0.015em;color:#e9f1ec;white-space:nowrap">The shopping assistant<br>that <em>shows its receipts</em>.</h1>
        <p style="margin-top:24px;font-size:19px;line-height:1.45;color:#9db5aa;max-width:430px">Ask any Shopify store. Every fact in the answer is checked against the store's own catalog first.</p>
      </div>
      <div style="position:relative;height:560px;overflow:hidden">
        <img src="{(STILLS / 'receipt.png').as_uri()}" style="position:absolute;right:44px;top:58px;width:1150px;border-radius:12px;box-shadow:0 30px 70px -20px rgba(0,0,0,0.6)">
        <div style="position:absolute;inset:0 auto 0 0;width:150px;background:linear-gradient(90deg,#0e2a22 8%,rgba(14,42,34,0))"></div>
      </div>
    </div>"""


def share() -> str:
    """The picture a link to the site shows when it is posted, 1200x630."""
    return f"""<style>{BASE} body {{ width: 1200px; height: 630px; background: #0e2a22; }}</style>
    <div class="dark" style="display:grid;grid-template-columns:520px 1fr;height:630px;align-items:center">
      <div style="padding-left:68px">
        <div style="display:flex;align-items:center;gap:14px">{MARK.format(s=46, fill="#e9f1ec", stroke="#0e2a22")}
          <span class="serif" style="font-size:56px;line-height:1;color:#e9f1ec">Vouch</span></div>
        <h1 class="serif" style="margin-top:36px;font-size:58px;line-height:1.04;letter-spacing:-0.015em;color:#e9f1ec">A shopping assistant that <em style="white-space:nowrap">shows its receipts</em>.</h1>
        <p style="margin-top:24px;font-size:20px;line-height:1.45;color:#9db5aa;max-width:400px">A Chrome extension for Shopify stores. Every fact in an answer is checked against the store's catalog first.</p>
      </div>
      <div style="position:relative;height:630px;overflow:hidden">
        <img src="{(STILLS / 'receipt.png').as_uri()}" style="position:absolute;right:40px;top:62px;width:1230px;border-radius:12px;box-shadow:0 30px 70px -20px rgba(0,0,0,0.6)">
        <div style="position:absolute;inset:0 auto 0 0;width:130px;background:linear-gradient(90deg,#0e2a22 8%,rgba(14,42,34,0))"></div>
      </div>
    </div>"""


SHARE = ROOT / "frontend" / "public" / "media" / "share.png"

PAGES = [
    ("screenshot-1-answer.png", (1280, 800), shot("Ask the store. Get an answer<br>you can <em>check</em>.", "answer.png", "On any Shopify store")),
    ("screenshot-2-receipt.png", (1280, 800), shot("Every answer comes with a <em>receipt</em>:<br>each fact, and where it came from.", "receipt.png", "Checked before you see it")),
    ("screenshot-3-corrected.png", (1280, 800), shot("When a draft claims too much,<br>the claim is <em>removed</em> before sending.", "caught.png", "A second pass checks every claim")),
    ("screenshot-4-on-this-page.png", (1280, 800), shot("It already knows which product<br>you are <em>looking at</em>.", "ready.png", "One click, no setup")),
    ("screenshot-5-privacy.png", (1280, 800), promise()),
    ("promo-small-440x280.png", (440, 280), tile()),
    ("promo-marquee-1400x560.png", (1400, 560), marquee()),
    (SHARE, (1200, 630), share()),
]


async def main() -> None:
    OUT.mkdir(exist_ok=True)
    async with async_playwright() as p:
        browser = await p.chromium.launch(channel="chromium")
        for name, (w, h), markup in PAGES:
            page = await browser.new_page(viewport={"width": w, "height": h})
            # Loaded from a file so the page may use the local fonts and stills.
            sheet = OUT / ".page.html"
            sheet.write_text(f"<!doctype html><meta charset=utf-8>{markup}")
            await page.goto(sheet.as_uri(), wait_until="load")
            await page.evaluate("document.fonts.ready")
            target = OUT / name  # an absolute path, as the share picture has, stands as it is
            await page.screenshot(path=str(target))
            await page.close()
            # The store rejects images with an alpha channel.
            Image.open(target).convert("RGB").save(target, optimize=True)
            print(target.name, Image.open(target).size, Image.open(target).mode)
        await browser.close()
    (OUT / ".page.html").unlink()


asyncio.run(main())
