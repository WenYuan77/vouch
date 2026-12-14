import { useState } from "react";
import { thumb } from "../lib/format";

const TINTS = ["#e7efe9", "#efe9df", "#e6ebf1", "#f1e6e4", "#ece8f1", "#e9f0ec"];

/**
 * A product picture, loaded from the store's own image host at thumbnail size.
 * Products without one (and pictures that fail to load) get a quiet lettered tile.
 */
export function ProductThumb({ image, title, width = 240 }: { image: string | null; title: string; width?: number }) {
  const [failed, setFailed] = useState(false);
  const src = failed ? null : thumb(image, width);
  if (src) {
    return (
      <img
        className="thumb"
        src={src}
        alt=""
        loading="lazy"
        decoding="async"
        referrerPolicy="no-referrer"
        onError={() => setFailed(true)}
      />
    );
  }
  let hash = 0;
  for (const ch of title) hash = (hash * 31 + ch.charCodeAt(0)) >>> 0;
  return (
    <span className="thumb thumb--blank" style={{ background: TINTS[hash % TINTS.length] }} aria-hidden>
      {title.trim().charAt(0).toUpperCase()}
    </span>
  );
}
