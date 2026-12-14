/** Things to personalise before sharing the link. */
export const SITE = {
  author: "Wen Yuan",
  role: "AI Engineer",
  linkedin: "https://www.linkedin.com/in/wenyuan77",
  github: "https://github.com/WenYuan77/vouch",
  breakScout: "https://break-scout.fly.dev/",
  /** The Chrome Web Store listing. Empty until there is one: the site then offers the zip instead. */
  chromeStore: (import.meta.env.VITE_CHROME_STORE_URL ?? "").trim(),
  extensionZip: "/downloads/vouch-extension.zip",
  video: { src: "/media/vouch-demo.mp4", poster: "/media/vouch-demo-poster.jpg" },
};

/** Stores offered as one-tap examples. Each was checked to publish a readable catalog. */
export const EXAMPLES = ["allbirds.com", "deathwishcoffee.com", "tentree.com", "brooklinen.com"];
