import type { Lang } from "./i18n";

const LOCALE: Record<Lang, string> = { en: "en-US", zh: "zh-CN" };

/** "$110", "$36.50", "CA$110": whole amounts lose their cents. */
export function money(amount: number, currency: string, lang: Lang = "en"): string {
  try {
    return new Intl.NumberFormat(LOCALE[lang], {
      style: "currency",
      currency,
      // Prices are quoted the way the assistant writes them: "$110", never "US$110".
      currencyDisplay: "narrowSymbol",
      minimumFractionDigits: Number.isInteger(amount) ? 0 : 2,
      maximumFractionDigits: 2,
    }).format(amount);
  } catch {
    return `${amount} ${currency}`;
  }
}

export function count(value: number, lang: Lang = "en"): string {
  return new Intl.NumberFormat(LOCALE[lang]).format(value);
}

export function seconds(ms: number): string {
  return `${(ms / 1000).toFixed(1)} s`;
}

export function usd(cost: number): string {
  if (cost <= 0) return "$0";
  return cost < 0.01 ? `$${cost.toFixed(4)}` : `$${cost.toFixed(2)}`;
}

/** A Shopify CDN image at a sensible size for a thumbnail. */
export function thumb(url: string | null, width: number): string | null {
  if (!url) return null;
  try {
    const parsed = new URL(url);
    if (parsed.hostname.endsWith("shopify.com") || parsed.pathname.includes("/cdn/shop/")) {
      parsed.searchParams.set("width", String(width));
    }
    return parsed.toString();
  } catch {
    return null;
  }
}
