/**
 * What the side panel knows about the tab it sits beside.
 *
 * The extension asks for `activeTab` only, so Chrome reveals a tab's address
 * after the user clicks the Vouch icon on it, and stops when the tab moves to
 * another site. Nothing on the page itself is ever read.
 */

// Only the handful of extension APIs used here; not worth a typings package.
// eslint-disable-next-line @typescript-eslint/no-explicit-any
declare const chrome: any;

const api = typeof chrome !== "undefined" && chrome.tabs ? chrome : null;

/** The tab's address, or `null` when Chrome does not let the extension see it. */
export function watchTab(onChange: (url: string | null) => void): () => void {
  const params = new URLSearchParams(window.location.search);
  if (!api) {
    // Opened as an ordinary page during development: the address comes from ?url=.
    onChange(params.get("url"));
    return () => undefined;
  }

  // A panel opened from the icon is bound to that tab; one opened from Chrome's
  // own side panel menu follows whichever tab is in front.
  const bound = Number(params.get("tab")) || null;
  let alive = true;
  const read = async () => {
    try {
      const tab = bound
        ? await api.tabs.get(bound)
        : (await api.tabs.query({ active: true, currentWindow: true }))[0];
      if (alive) onChange(tab?.url ?? null);
    } catch {
      if (alive) onChange(null);
    }
  };

  // Look again as soon as the tab starts to go somewhere, not when the new page
  // has finished loading: a slow page would leave the old store on show meanwhile.
  const onUpdated = (tabId: number, change: { url?: string; status?: string }) => {
    if ((!bound || tabId === bound) && (change.url !== undefined || change.status !== undefined)) void read();
  };
  const onActivated = () => {
    if (!bound) void read();
  };
  const onMessage = (message: { type?: string; tabId?: number }) => {
    if (message?.type === "vouch:clicked" && (!bound || message.tabId === bound)) void read();
  };
  api.tabs.onUpdated.addListener(onUpdated);
  api.tabs.onActivated.addListener(onActivated);
  api.runtime.onMessage.addListener(onMessage);
  void read();
  return () => {
    alive = false;
    api.tabs.onUpdated.removeListener(onUpdated);
    api.tabs.onActivated.removeListener(onActivated);
    api.runtime.onMessage.removeListener(onMessage);
  };
}

export interface Place {
  /** Host name of the site in the tab. */
  host: string;
  /** Handle of the product page that is open, if it is one. */
  handle: string | null;
}

const PRODUCT = /\/products\/([^/?#]+)/;

/**
 * Reads a tab address as a place in a store. Returns `null` for anything that
 * cannot be a public store: browser pages, files, bare IP addresses, localhost.
 */
export function placeOf(url: string | null): Place | null {
  if (!url) return null;
  let parsed: URL;
  try {
    parsed = new URL(url);
  } catch {
    return null;
  }
  if (parsed.protocol !== "https:" && parsed.protocol !== "http:") return null;
  const host = parsed.hostname.toLowerCase();
  if (!host.includes(".") || /^[\d.]+$/.test(host) || host.includes(":")) return null;
  const match = PRODUCT.exec(parsed.pathname);
  let handle: string | null = null;
  if (match) {
    try {
      handle = decodeURIComponent(match[1]).toLowerCase();
    } catch {
      handle = null;
    }
  }
  return { host, handle };
}

/** The store's key on the server: the host without a leading "www.". */
export const slugOf = (host: string) => host.replace(/^www\./, "");
