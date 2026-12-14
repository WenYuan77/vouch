/** Things to personalise before sharing the link. */
export const SITE = {
  author: "Wen Yuan",
  role: "AI Engineer",
  linkedin: "https://www.linkedin.com/in/wenyuan77",
  github: "https://github.com/WenYuan77/vouch",
  breakScout: "https://github.com/WenYuan77/break-scout",
  /** The Chrome Web Store listing. Empty until there is one: the site then offers the zip instead. */
  chromeStore: (import.meta.env.VITE_CHROME_STORE_URL ?? "").trim(),
  extensionZip: "/downloads/vouch-extension.zip",
  /** The demo film, one cut per language: its own narration, captions and cards. */
  video: {
    en: { src: "/media/vouch-demo.mp4", poster: "/media/vouch-demo-poster.jpg" },
    zh: { src: "/media/vouch-demo.zh.mp4", poster: "/media/vouch-demo-poster.zh.jpg" },
  },
};

/** Stores offered as one-tap examples. Each was checked to publish a readable catalog. */
export const EXAMPLES = ["allbirds.com", "deathwishcoffee.com", "tentree.com", "brooklinen.com"];
