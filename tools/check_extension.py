"""Checks, in a real Chrome, what the extension is able to see.

The privacy page makes promises that rest on Chrome's permission model, so this
loads a build of the extension with the manifest that ships (sidePanel and
activeTab, nothing else) and looks from the extension's own side:

  1. before the icon is clicked, it cannot see any tab's address;
  2. clicking the icon reveals the address of that one tab and opens the side panel;
  3. the address stays visible while the tab stays on that site;
  4. once the tab moves to another site, the address is hidden again.

The click is Chrome's own action trigger, sent through the DevTools protocol,
so the grant is the one a person's click produces. No Vouch server is needed.

    uv run --with playwright python tools/check_extension.py [path/to/extension]
"""
import asyncio
import json
import shutil
import sys
import tempfile
from pathlib import Path

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
EXTENSION = Path(sys.argv[1]).resolve() if len(sys.argv) > 1 else ROOT / "dist-extension"
STORE = "https://www.allbirds.com/collections/mens"
SAME_SITE = "https://www.allbirds.com/collections/womens"
ELSEWHERE = "https://example.com/"
TABS = "chrome.tabs.query({}).then(ts => ts.map(t => ({id: t.id, url: t.url ?? null})))"


def check(passed: bool, what: str, detail: object = "") -> None:
    print(("  ok    " if passed else "  FAIL  ") + what + (f"  {detail}" if detail and not passed else ""))
    if not passed:
        raise SystemExit(1)


async def main() -> None:
    manifest = json.loads((EXTENSION / "manifest.json").read_text())
    print(f"extension: {EXTENSION}")
    check(sorted(manifest["permissions"]) == ["activeTab", "sidePanel"], "manifest asks for sidePanel and activeTab only", manifest["permissions"])
    check(not manifest.get("host_permissions") and not manifest.get("content_scripts"), "no host permissions, no content scripts")

    profile = Path(tempfile.mkdtemp(prefix="vouch-check-"))
    async with async_playwright() as p:
        ctx = await p.chromium.launch_persistent_context(
            str(profile),
            channel="chromium",
            headless=True,
            args=[f"--disable-extensions-except={EXTENSION}", f"--load-extension={EXTENSION}", "--enable-unsafe-extension-debugging"],
        )
        worker = ctx.service_workers[0] if ctx.service_workers else await ctx.wait_for_event("serviceworker", timeout=15000)
        extension_id = worker.url.split("/")[2]
        await asyncio.sleep(1.0)
        for extra in ctx.pages[1:]:  # the welcome tab the extension opens on install
            await extra.close()
        shop = ctx.pages[0]
        await shop.goto(STORE, wait_until="domcontentloaded", timeout=60000)

        tabs = await worker.evaluate(TABS)
        check(all(t["url"] is None for t in tabs), "before the click, no tab's address is visible", tabs)

        browser = await ctx.browser.new_browser_cdp_session()
        targets = (await browser.send("Target.getTargets", {"filter": [{"type": "tab"}]}))["targetInfos"]
        target = next(t["targetId"] for t in targets if t["type"] == "tab" and "allbirds" in t["url"])
        await browser.send("Extensions.triggerAction", {"id": extension_id, "targetId": target})
        await asyncio.sleep(2.0)

        tabs = await worker.evaluate(TABS)
        check([t["url"] for t in tabs] == [shop.url], "after the click, the clicked tab's address is visible", tabs)
        contexts = await worker.evaluate("chrome.runtime.getContexts({}).then(cs => cs.map(c => ({type: c.contextType, url: c.documentUrl})))")
        panel = [c for c in contexts if c["type"] == "SIDE_PANEL"]
        check(len(panel) == 1 and f"panel.html?tab={tabs[0]['id']}" in panel[0]["url"], "the side panel opened, bound to that tab", contexts)

        await shop.goto(SAME_SITE, wait_until="domcontentloaded", timeout=60000)
        await asyncio.sleep(1.5)
        tabs = await worker.evaluate(TABS)
        check((tabs[0]["url"] or "").startswith("https://www.allbirds.com/"), "on another page of the same site, the address is still visible", tabs)

        await shop.goto(ELSEWHERE, wait_until="domcontentloaded", timeout=60000)
        await asyncio.sleep(1.5)
        tabs = await worker.evaluate(TABS)
        check(tabs[0]["url"] is None, "on a different site, the address is hidden again", tabs)
        await ctx.close()
    shutil.rmtree(profile, ignore_errors=True)
    print("all checks passed")


asyncio.run(main())
