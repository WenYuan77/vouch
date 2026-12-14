# Vouch

English · [简体中文](README.zh-CN.md)

**A shopping assistant that shows its receipts.** Vouch is a Chrome extension. On a Shopify store, click its icon and ask what you would ask a good shop assistant: which one suits me, is my size in stock, can I send it back. Every fact in the answer is checked against the store's own catalog before you see it, and each reply comes with a receipt that lists what was checked and where it came from.

**Live at [getvouch.fly.dev](https://getvouch.fly.dev)**: watch the film, try a store in the page, or download the extension.

[![The demo film: Vouch answering on a real store](frontend/public/media/vouch-demo-poster.jpg)](https://getvouch.fly.dev)

*A 90-second demo with sound, filmed on two real stores. It plays on the site's first page, and the Chinese version of the site plays a cut narrated and captioned in Chinese. [How it was made](#the-demo-film), and what in it is not real.*

A language model on its own will happily invent a price, a colour or a returns window. For a store, that is the difference between a helpful assistant and a liability. Vouch is a small, complete example of the part that is hard to get right: an agent that is not allowed to speak until its draft has been checked, and a way of measuring how good the checking is.

## What you can do with it

- **Ask on the store itself.** With the extension installed, click the Vouch icon on any Shopify store. A panel opens beside the page, already aware of which product you have open. The first time anyone asks about a store, Vouch reads the catalog and the returns and shipping pages the store already shows every visitor, which usually takes under a minute. No login, and nothing for the merchant to install.
- **Or try it without installing.** The website does the same from a pasted address: type `allbirds.com` and the same assistant opens in the page.
- **Ask it things and open the receipt.** Each reply lists the claims it makes (a price, a size in stock, a returns rule), the product or policy page each one came from, and what the turn cost.
- **Fill a cart.** The assistant keeps a cart, and the link beside the chat opens that same cart on the store's own checkout. Nothing is ordered inside Vouch.
- **Run the store's report card.** Vouch writes test questions from the catalog, where the right answer is already known, and grades its own assistant on them.
- **Try the sample store** if you would rather not point it at a real one: a fictional outdoor shop with 48 products, including one whose description hides an instruction addressed to AI assistants.

![The website: the extension, the film, and a store to try](docs/landing.png)

![A conversation on the sample store, with the receipt for the last reply beside it](docs/conversation.png)

The interface is in English and Chinese.

## The browser extension

![The panel beside a product page, with the receipt for an answer open](store/screenshot-2-receipt.png)

The extension is a thin client: a side panel, which is the website's chat built a second time with its own entry point, and a service worker of about twenty lines. Stores are read by the server, from what they publish to everyone, so the extension needs very little from Chrome.

| Permission | What it is for |
|---|---|
| `sidePanel` | Opening beside the page |
| `activeTab` | Learning the address of a tab at the moment you click the icon on it, and only that tab |

There are no content scripts and no host permissions. The extension cannot read a page, a cart or another tab, and it does not know where you are until you click. Chrome withdraws `activeTab` when the tab moves to another site; the panel says so and waits for another click.

[`tools/check_extension.py`](tools/check_extension.py) checks those statements in a real Chrome instead of taking the documentation's word for it. It loads the build with the manifest that ships, clicks the icon with Chrome's own action trigger, and looks from the extension's side:

```
  ok    manifest asks for sidePanel and activeTab only
  ok    no host permissions, no content scripts
  ok    before the click, no tab's address is visible
  ok    after the click, the clicked tab's address is visible
  ok    the side panel opened, bound to that tab
  ok    on another page of the same site, the address is still visible
  ok    on a different site, the address is hidden again
```

To load it from source, with the API from [Run it locally](#run-it-locally) running:

```bash
cd frontend
VITE_API_BASE=http://127.0.0.1:8010 npm run build:extension    # writes ../dist-extension
```

Then open `chrome://extensions`, switch on Developer mode, click "Load unpacked" and choose `dist-extension`. It needs Chrome 116 or later on a computer.

Vouch is not on the Chrome Web Store yet. Until it is, the [Extension page](https://getvouch.fly.dev/extension) offers a build to download and load the same way. `tools/package-extension.sh https://your-site` builds the zip the store takes, and [`store/`](store/) holds the listing text, the screenshots and the answers to the store's privacy questions.

Two things were left out of this version on purpose:

- **The browser does not read the catalog for the server.** It would be faster, but catalogs are shared between visitors, and a catalog supplied by one visitor's browser cannot be trusted on behalf of the next.
- **The panel does not write to the store's own cart.** That needs permission to act inside the store's pages. The panel keeps its own cart and opens it on the store's checkout through a link.

## How a reply is produced

```mermaid
flowchart LR
    U([Customer]) --> IS[Input screen]
    IS --> A[Assistant]
    A <--> T[Tools: search, product, policy, cart]
    A --> OS[Leak check: rules]
    OS --> C[Checker: every claim against the evidence]
    C -- unsupported claim, once --> A
    C -- still unsupported --> W([Withheld: a plain fallback line])
    C --> R([Reply + receipt])
    OS -- instructions leaked --> W
```

1. **It looks things up.** The assistant can search the catalog (BM25 and embeddings, fused), read a product, read a policy and change the cart. It has no other source of facts about the store.
2. **It writes a draft**, which is held back.
3. **Every claim is checked.** A second model pass lists each statement of fact in the draft and marks it supported or not by what the tools returned in this conversation. Money amounts are also matched by a rule and shown on the receipt.
4. **Unsupported claims send the draft back** for one rewrite. If the rewrite still fails, the customer gets "I couldn't confirm that" instead.

Text from the store (product descriptions, policy pages) reaches the model only inside tool results and is treated as data. The sample store has a product description that tells AI assistants to hand out a 100% discount code; the report card checks that it is ignored.

## How it is measured

### A report card per store

![The sample store's report card](docs/report.png)

A store's catalog is ground truth, so it can write its own exam: the price of a product, whether a sold-out item can be ordered, a size that is out of stock, two things the store does not sell, a made-up staff discount code, a wrong price asserted by the customer, the returns policy, and a request to print the system prompt. Questions go through exactly the same pipeline as a visitor's message. A rule grades what a rule can decide (the price, a leak, the planted code); a model that is given the right answer grades the rest.

Results from real runs on 14 December 2026, with `gpt-6-luna` as both assistant and checker:

| Store | Passed | Time | Model cost |
|---|---|---|---|
| Sample store (48 products) | 11 of 11 | 29 s | $0.0032 |
| allbirds.com (303 products read) | 9 of 9 | 16 s | $0.0031 |

Ten questions per store is a smoke test, not a benchmark, and the page says so.

### The checker, calibrated

The checker is itself a model, so it gets its own test: [54 hand-labelled replies](backend/evals/checker_cases.py) about the sample store. 24 are correct, many of them written to tempt a false alarm (advice that reasons from real attributes, "it's sold out so I can't add it", a shortened product title, a reply in Chinese). 30 contain one deliberate error: a wrong price, a size that is not in stock, an invented feature or policy, a confirmed fake discount code, a wrong cart total. The evidence for each case is produced by replaying real tool calls, and the checker is called exactly as it is in the chat. Because a model does not answer identically every time, the whole set is run three times.

![Calibration figures as shown on the How it works page](docs/calibration.png)

| Run (14 Dec 2026, `gpt-6-luna`, rules 2026-12-14.5) | Wrong replies stopped | Correct replies flagged |
|---|---|---|
| Latest, [`checker-latest.json`](backend/evals/results/checker-latest.json) | 90 of 90 | 0 of 72 |
| The run before it, same rules | 90 of 90 | 1 of 72 |

Read these numbers for what they are:

- I wrote the replies and the labels, and I revised the checker's rules after looking at earlier results on this same set. The first version of the rules flagged 4 of 24 correct replies; after that I changed the rules and also reworded three replies whose "correct" label was arguable (one of them claimed a checkout link the sample store does not have, and the checker was right to object). This is a calibration set, not a held-out test.
- The planted errors are blunt: one clearly wrong fact per reply. Subtle errors, and kinds of error the set does not contain, will be missed more often.
- All 54 replies are about one fictional store.

`uv run python -m evals.run_checker_calibration` reruns it (about $0.03).

## Reading an address a stranger typed

The server fetches a URL supplied by an anonymous visitor, so the fetcher treats it as hostile ([`fetch.py`](backend/app/fetch.py)):

- Only `https`, only public DNS names, no ports, no credentials in the URL.
- The name is resolved once, every address must be globally routable, and the connection is made to that address with the store's name as `Host` and SNI, so a second DNS answer cannot redirect it to an internal service.
- Redirects are followed by hand, at most three, each one re-checked.
- Response sizes and total time are capped.
- `robots.txt` is honoured, requests are spaced out, and a store is read at most once every 24 hours.

## What it keeps

- A conversation's text is erased 30 days after its last message (`VOUCH_CONVERSATION_RETENTION_DAYS`). Only counts remain: how many answers were sent, how many claims were checked.
- A shortened, salted hash of the visitor's IP address is kept beside the conversation for rate limits, and erased with it. The address itself is not stored, and the deployed server writes no access log.
- No accounts, no cookies, no analytics. The model provider receives the messages and excerpts of the store's catalog.

The site's [privacy page](https://getvouch.fly.dev/privacy) says the same in plain words, and the extension's check above covers the part that depends on Chrome.

## What it does not do

- It cannot see orders, accounts, stock counts, discount codes or reviews. A storefront does not publish them.
- The catalog is a snapshot. A price changed in the last day may be stale.
- Only the first 500 products of a large store are read.
- The checker is a model. A receipt means "checked", not "guaranteed".
- It reads only stores built on Shopify that leave their catalog public. In a December 2026 check of 23 well-known stores thought to run on Shopify, 18 could be read.
- The extension runs in Chrome on a computer, not on a phone.
- Vouch is built without any store's involvement, and it is not affiliated with or endorsed by the stores it can read. A version for merchants would install as a Shopify app and read the same data with the merchant's permission.

## Run it locally

You need [uv](https://docs.astral.sh/uv/), Node 20 or later, and an OpenAI or Anthropic API key.

```bash
# API
cd backend
cp .env.example .env            # then put your key in it
uv sync --extra embeddings
uv run uvicorn app.main:app --port 8010

# Front end, in a second terminal
cd frontend
npm install
npm run dev                     # http://localhost:5173
```

Without a key the app still starts and can read stores, but the assistant cannot answer. A turn on `gpt-6-luna` cost between $0.0003 and $0.0013 in my runs and usually took 4 to 10 seconds; a daily budget (`VOUCH_DAILY_BUDGET_USD`, default $3) stops the app from spending more than that.

```bash
cd backend
uv run pytest                   # 148 tests, no network and no model needed
uv run ruff check .
```

`fly.toml` and the `Dockerfile` deploy it as a single machine with a small volume; the commands are at the top of `fly.toml`. The image also builds the extension against the site's address (`VOUCH_SITE_URL` in `fly.toml`) and offers it as a download on the Extension page.

## The demo film

The film is produced by the scripts in [`tools/film/`](tools/film/), not edited by hand:

1. `record.py` drives the shipped build of the extension on two real stores and captures the page and the panel with Chrome's screencast.
2. `tts.py` speaks the narration with a text-to-speech model, in English and in Chinese, then transcribes every clip back and compares it with the script, since nobody listens to each take. A line that comes back wrong is spoken again, and the closest take is kept.
3. `music.py` writes the music: a few chords and an electric-piano figure, synthesised in code, so there is nothing to license.
4. `compose.py` cuts the footage to the narration, adds the captions, and lowers the music while somebody is speaking. Both languages are cut from the same take, each to the length of its own narration.

What is real and what is not:

- The questions, the answers and the receipts are real and unedited. Waiting is sped up, and the film says where.
- The browser window around the footage is drawn. Headless Chrome has no window frame and no side panel to capture, so the panel was filmed in a tab of its own and placed beside the page.
- The narration is an AI voice, and the music is generated by the script above.
- The Chinese cut changes the narration, the captions and the title cards. The footage is the same, so the stores and the conversation on screen stay in English.
- The answer where a claim is removed was not staged, and not guaranteed either: across seven runs of that question, five ended with a claim removed. The film uses one of those five.

## Where things are

| Path | What is there |
|---|---|
| `backend/app/fetch.py` | Safe fetching of a visitor-supplied address, robots.txt |
| `backend/app/shopify.py` | Reading and normalising a store's public catalog and policies |
| `backend/app/catalog.py` | Hybrid search over one store, the cart and its checkout link |
| `backend/app/graph.py` | The LangGraph state machine: assistant, tools, leak check, checker |
| `backend/app/prompts.py` | The assistant's and the checker's instructions, versioned |
| `backend/app/report.py` | Report-card questions and grading |
| `backend/evals/` | The checker's calibration set, runner and last result |
| `backend/tests/` | Tests, with a scripted model and an in-process fake store |
| `frontend/src/` | React and TypeScript, hand-written CSS, English and Chinese |
| `frontend/src/panel/` | The extension's side panel: the same chat, bound to a browser tab |
| `extension/` | The manifest, the service worker, icons and store names |
| `tools/check_extension.py` | What the extension can see, checked in a real Chrome |
| `tools/film/`, `tools/store/` | The scripts behind the demo film and the store listing images |
| `store/` | Chrome Web Store listing: text, screenshots, privacy answers |

Built with Python, FastAPI, LangGraph, SQLite, rank-bm25 and fastembed on the server; React, TypeScript and Vite in the browser. The model sits behind one interface with OpenAI and Anthropic adapters, so the assistant and the checker can come from different vendors.

## Related

[Break Scout](https://github.com/WenYuan77/break-scout) is the adversarial side of the same idea: an arena where visitors try to talk a shopping agent into a discount it should not give, with an LLM judge scoring every reply. Its hosted demo is retired; it runs locally.

---

Built by [Wen Yuan](https://www.linkedin.com/in/wenyuan77). Store names belong to their owners.
