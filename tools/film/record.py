"""Film the extension on real stores.

Both the store page and the panel are captured with Chrome's own screencast at
2x, each frame stamped with the same clock, so the two can be laid side by side
afterwards. Mouse positions and scene marks go to events.json.

The build filmed is the one that ships (sidePanel + activeTab only); the icon
click is Chrome's own action trigger, so what the panel can see is what a real
user's panel can see. The panel is filmed in a tab of its own because headless
Chrome has no side panel to capture.
"""
import asyncio, base64, json, os, shutil, sys, time
from pathlib import Path
from playwright.async_api import async_playwright

HERE = Path(__file__).resolve().parent
EXT = os.environ.get("VOUCH_EXTENSION_DIR", str(HERE.parents[1] / "dist-extension"))
TAKE = HERE / "takes" / (sys.argv[1] if len(sys.argv) > 1 else "take")
PROFILE = HERE / "takes" / ".profile"

W, H = 1500, 644          # the browser window's content area, in CSS pixels
PANEL_W = 400
CHROME_H = 84             # tab strip 40 + toolbar 44, drawn afterwards
ICON = (W - 122, 62)      # where the Vouch icon sits in that drawn toolbar

STORE_1 = "https://www.taylorstitch.com/products/cadet-shirt-in-rainfall-cotton-hemp-twill-2612"
STORE_2 = "https://www.deathwishcoffee.com/products/2027-death-wish-coffee-mug"
Q1 = "Is this in stock in a medium, and can I return it if it doesn't fit?"
Q2 = "Do you have a discount code for me?"
Q3 = "What's your strongest coffee, and how much is a bag?"

events: list[dict] = []
frames: dict[str, list] = {"shop": [], "panel": []}
state = {"panel_open": False, "cursor": (W * 0.55, CHROME_H + H * 0.5)}


def log(kind: str, **data) -> None:
    events.append({"t": time.time(), "type": kind, **data})
    if kind == "mark":
        print(f"  [{time.strftime('%H:%M:%S')}] {data['name']}", flush=True)


def origin(space: str) -> tuple[float, float]:
    """Top-left of a space, in window coordinates."""
    if space == "panel":
        return (W - PANEL_W, CHROME_H)
    if space == "shop":
        return (0, CHROME_H)
    return (0, 0)


async def glide(space: str, x: float, y: float, page=None, seconds: float = 0.9) -> None:
    """Moves the cursor to (x, y) of a space, easing in and out, and logs the path."""
    ox, oy = origin(space)
    x0, y0 = state["cursor"]
    x1, y1 = ox + x, oy + y
    steps = max(8, int(seconds * 50))
    for i in range(1, steps + 1):
        k = i / steps
        k = k * k * (3 - 2 * k)
        cx, cy = x0 + (x1 - x0) * k, y0 + (y1 - y0) * k
        log("cursor", x=round(cx, 1), y=round(cy, 1))
        await asyncio.sleep(seconds / steps)
    state["cursor"] = (x1, y1)
    if page is not None:
        await page.mouse.move(x, y)


async def click_at(space: str, page, locator=None, seconds: float = 0.9, dx: float = 0, dy: float = 0) -> None:
    box = await locator.bounding_box()
    x, y = box["x"] + box["width"] / 2 + dx, box["y"] + box["height"] / 2 + dy
    await glide(space, x, y, page, seconds)
    await asyncio.sleep(0.18)
    log("click")
    await page.mouse.click(x, y)


async def cast(ctx, page, name: str):
    out = TAKE / name
    out.mkdir(parents=True, exist_ok=True)
    cdp = await ctx.new_cdp_session(page)

    def on_frame(ev):
        index = len(frames[name])
        (out / f"{index:06d}.jpg").write_bytes(base64.b64decode(ev["data"]))
        frames[name].append([ev["metadata"]["timestamp"], index])
        asyncio.ensure_future(cdp.send("Page.screencastFrameAck", {"sessionId": ev["sessionId"]}))

    cdp.on("Page.screencastFrame", on_frame)
    await cdp.send("Page.startScreencast", {"format": "jpeg", "quality": 82, "everyNthFrame": 2})
    return cdp


async def snap(page, name: str) -> None:
    """A still of a page that is not moving: the screencast only sends frames when pixels change."""
    index = len(frames[name])
    await page.screenshot(path=str(TAKE / name / f"{index:06d}.jpg"), type="jpeg", quality=86)
    frames[name].append([time.time(), index])


async def scroll(page, name: str, dy: int, seconds: float = 1.0) -> None:
    steps = max(6, int(seconds * 30))
    for _ in range(steps):
        await page.mouse.wheel(0, dy / steps)
        await asyncio.sleep(seconds / steps)
    await asyncio.sleep(0.25)
    await snap(page, name)


async def dismiss_popups(page) -> None:
    """Closes what a visitor would close: the newsletter offer and the cookie notice."""
    for selector in (
        'button[aria-label="Close dialog"]', 'button[aria-label="Close form"]', ".klaviyo-close-form",
        'button[aria-label*="close" i]:visible', "#shopify-pc__banner__btn-decline", 'button:has-text("Decline")',
        'button:has-text("No, thanks")',
    ):
        try:
            target = page.locator(selector).first
            if await target.is_visible(timeout=400):
                await target.click(timeout=1500)
                await asyncio.sleep(0.6)
        except Exception:
            pass


async def answers(panel) -> int:
    return await panel.locator(".strip").count()


async def ask(panel, text: str, name: str) -> None:
    before = await answers(panel)
    await click_at("panel", panel, panel.locator(".composer textarea"), 0.8)
    await asyncio.sleep(0.3)
    log("mark", name=f"{name}_type")
    await panel.keyboard.type(text, delay=34)
    await asyncio.sleep(0.45)
    await panel.keyboard.press("Enter")
    log("mark", name=f"{name}_sent")
    for _ in range(240):
        if await answers(panel) > before:
            break
        await asyncio.sleep(0.25)
    await asyncio.sleep(0.5)
    log("mark", name=f"{name}_done")


async def main() -> None:
    shutil.rmtree(PROFILE, ignore_errors=True)
    shutil.rmtree(TAKE, ignore_errors=True)
    TAKE.mkdir(parents=True)
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            str(PROFILE), channel="chromium", headless=True,
            args=[f"--disable-extensions-except={EXT}", f"--load-extension={EXT}",
                  "--enable-unsafe-extension-debugging", "--force-device-scale-factor=2"],
            viewport={"width": W, "height": H}, device_scale_factor=2,
        )
        sw = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker", timeout=15000)
        ext_id = sw.url.split("/")[2]
        await asyncio.sleep(1.2)
        for extra in ctx.pages[1:]:
            await extra.close()
        shop = ctx.pages[0]
        browser = await ctx.browser.new_browser_cdp_session()

        async def click_icon() -> None:
            found = await browser.send("Target.getTargets", {"filter": [{"type": "tab"}]})
            host = shop.url.split("/")[2]
            target = next(t["targetId"] for t in found["targetInfos"] if t["type"] == "tab" and host in t["url"])
            await glide("chrome", *ICON, seconds=1.0)
            await asyncio.sleep(0.2)
            log("click")
            await browser.send("Extensions.triggerAction", {"id": ext_id, "targetId": target})

        # ---------------------------------------------------- before the camera rolls
        await shop.goto(STORE_1, wait_until="domcontentloaded", timeout=60000)
        await asyncio.sleep(9)
        await dismiss_popups(shop)
        await asyncio.sleep(2)
        await dismiss_popups(shop)
        await shop.screenshot(path=str(TAKE / "preroll.png"))
        tabs = await sw.evaluate("chrome.tabs.query({}).then(ts => ts.map(t => ({id: t.id, active: t.active})))")
        tab_id = tabs[0]["id"]
        # The panel gets a window of its own, so that sizing it leaves the store's window alone.
        async with ctx.expect_page() as opening:
            await browser.send("Target.createTarget", {"url": "about:blank", "newWindow": True})
        panel = await opening.value
        await panel.set_viewport_size({"width": PANEL_W, "height": H})
        await shop.set_viewport_size({"width": W, "height": H})
        await cast(ctx, shop, "shop")
        await cast(ctx, panel, "panel")
        await shop.mouse.move(W * 0.55, H * 0.5)
        await asyncio.sleep(0.6)
        await snap(shop, "shop")

        # ---------------------------------------------------- 1. on a store, with a question
        log("url", text="taylorstitch.com/products/cadet-shirt-in-rainfall-cotton-hemp-twill", title="The Cadet Shirt in Rainfall Cotton Hemp Twill | Taylor Stitch")
        log("mark", name="store")
        await glide("shop", 930, 250, shop, 1.3)
        await asyncio.sleep(0.5)
        await scroll(shop, "shop", 220, 1.1)
        await asyncio.sleep(1.0)
        await scroll(shop, "shop", -220, 1.0)
        await glide("shop", 1010, 380, shop, 0.9)
        await asyncio.sleep(1.2)

        # ---------------------------------------------------- 2. click the icon, the store is read
        await click_icon()
        log("mark", name="click")
        log("panel", open=True)
        state["panel_open"] = True
        await asyncio.gather(
            shop.set_viewport_size({"width": W - PANEL_W, "height": H}),
            panel.goto(f"chrome-extension://{ext_id}/panel.html?tab={tab_id}"),
        )
        await snap(shop, "shop")
        await panel.wait_for_selector(".composer textarea", timeout=180000)
        log("mark", name="ready")
        await glide("panel", 200, 500, panel, 1.0)
        await asyncio.sleep(2.6)

        # ---------------------------------------------------- 3. ask, and the answer
        await ask(panel, Q1, "q1")
        await glide("panel", 366, 250, panel, 0.8)
        await asyncio.sleep(4.5)

        # ---------------------------------------------------- 4. the receipt
        await click_at("panel", panel, panel.locator(".strip").last, 0.9)
        log("mark", name="receipt")
        await asyncio.sleep(1.2)
        await glide("panel", 366, 330, panel, 0.8)
        await asyncio.sleep(3.2)
        for _ in range(26):
            await panel.mouse.wheel(0, 10)
            await asyncio.sleep(0.03)
        await asyncio.sleep(3.6)
        await click_at("panel", panel, panel.locator(".side__close"), 0.7)
        log("mark", name="receipt_closed")
        await asyncio.sleep(0.8)

        # ---------------------------------------------------- 6. another store
        log("mark", name="leave")
        await shop.goto(STORE_2, wait_until="domcontentloaded", timeout=60000)
        log("url", text="deathwishcoffee.com/products/2027-death-wish-coffee-mug", title="2027 Death Wish Coffee Mug | Death Wish Coffee")
        await asyncio.sleep(3.0)
        await dismiss_popups(shop)
        await snap(shop, "shop")
        log("mark", name="store2")
        await asyncio.sleep(1.2)
        await click_icon()
        log("mark", name="click2")
        await panel.wait_for_selector(".pnl__viewing", timeout=120000)
        log("mark", name="ready2")
        await asyncio.sleep(1.6)
        # The same question is asked until an answer comes back corrected (or five times).
        # Only one attempt is used in the film; the others are real answers left on the floor.
        resting = state["cursor"]
        for attempt in range(1, 6):
            await ask(panel, Q3, f"q3_{attempt}")
            label = await panel.locator(".strip").last.inner_text()
            print(f"  attempt {attempt}: {label!r}", flush=True)
            if "removed" in label or attempt == 5:
                log("mark", name="chosen", attempt=attempt, corrected="removed" in label)
                break
            await asyncio.sleep(1.0)
            await panel.locator(".pnl__icon").nth(1).click()
            await panel.locator(".pnl__menu button").first.click()
            await asyncio.sleep(1.2)
            state["cursor"] = resting
            log("cursor", x=resting[0], y=resting[1])
        await glide("panel", 366, 250, panel, 0.8)
        await asyncio.sleep(4.5)
        await click_at("panel", panel, panel.locator(".strip").last, 0.9)
        log("mark", name="receipt2")
        await asyncio.sleep(1.0)
        await glide("panel", 366, 330, panel, 0.8)
        await asyncio.sleep(3.4)
        for _ in range(30):
            await panel.mouse.wheel(0, 10)
            await asyncio.sleep(0.03)
        await asyncio.sleep(4.2)
        log("mark", name="end")
        await asyncio.sleep(0.5)

        await panel.screenshot(path=str(TAKE / "final-panel.png"))
        (TAKE / "events.json").write_text(json.dumps({"events": events, "frames": frames, "layout": {"W": W, "H": H, "PANEL_W": PANEL_W, "CHROME_H": CHROME_H, "ICON": ICON}}))
        print("frames:", {k: len(v) for k, v in frames.items()})
        print("panel text:", (await panel.inner_text(".turns"))[:900])
        print("receipt:", (await panel.inner_text(".side__receipt"))[:900])
        await ctx.close()


asyncio.run(main())
