import type { AppConfig, Calibration, Product, StoreCard, StoreListItem, Totals } from "./types";

export class ApiError extends Error {
  code: string;
  constructor(code: string, message: string) {
    super(message);
    this.code = code;
  }
}

/**
 * Where the API lives. The website is served by the API itself, so this is
 * empty there; the browser extension is built with the site's address.
 */
export const API_BASE = (import.meta.env.VITE_API_BASE ?? "").replace(/\/$/, "");

async function getJson<T>(path: string): Promise<T> {
  const response = await fetch(API_BASE + path);
  if (!response.ok) {
    let code = "http";
    let message = `Request failed (${response.status})`;
    try {
      const detail = await response.json();
      code = detail.code ?? code;
      message = detail.message ?? message;
    } catch {
      /* keep defaults */
    }
    throw new ApiError(code, message);
  }
  return response.json() as Promise<T>;
}

export const fetchConfig = () => getJson<AppConfig>("/api/config");
export const fetchStores = () => getJson<{ stores: StoreListItem[]; totals: Totals }>("/api/stores");
export const fetchCalibration = () => getJson<Calibration>("/api/calibration");
export const fetchProduct = (slug: string, handle: string) =>
  getJson<Product>(`/api/stores/${encodeURIComponent(slug)}/products/${encodeURIComponent(handle)}`);
export const fetchStore = (slug: string) => getJson<StoreCard>(`/api/stores/${encodeURIComponent(slug)}`);

/**
 * POSTs `body` and invokes `onEvent` for every server-sent event in the reply.
 * These endpoints are POSTs, so the stream is read by hand rather than with
 * EventSource (which only supports GET).
 */
export async function postStream(
  path: string,
  body: unknown,
  onEvent: (event: string, data: any) => void,
  signal?: AbortSignal,
): Promise<void> {
  const response = await fetch(API_BASE + path, {
    method: "POST",
    headers: { "content-type": "application/json" },
    signal,
    body: JSON.stringify(body ?? {}),
  });

  if (!response.ok || !response.body) {
    let code = "http";
    let message = "The server could not take that request.";
    try {
      const detail = await response.json();
      code = detail.code ?? code;
      message = detail.message ?? message;
    } catch {
      /* keep defaults */
    }
    throw new ApiError(code, message);
  }

  const reader = response.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    let boundary = buffer.indexOf("\n\n");
    while (boundary !== -1) {
      const frame = buffer.slice(0, boundary);
      buffer = buffer.slice(boundary + 2);
      let event = "message";
      let data = "";
      for (const line of frame.split("\n")) {
        if (line.startsWith("event: ")) event = line.slice(7);
        else if (line.startsWith("data: ")) data += line.slice(6);
      }
      if (data) onEvent(event, JSON.parse(data));
      boundary = buffer.indexOf("\n\n");
    }
  }
}
