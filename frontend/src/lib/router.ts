import { useEffect, useState } from "react";

export type Route =
  | { page: "home" }
  | { page: "how" }
  | { page: "extension" }
  | { page: "privacy" }
  | { page: "store"; slug: string; tab: "chat" | "report" };

export function parseRoute(pathname: string): Route {
  const parts = pathname.split("/").filter(Boolean).map(decodeURIComponent);
  if (parts[0] === "how") return { page: "how" };
  if (parts[0] === "extension") return { page: "extension" };
  if (parts[0] === "privacy") return { page: "privacy" };
  if (parts[0] === "s" && parts[1]) {
    return { page: "store", slug: parts[1].toLowerCase(), tab: parts[2] === "report" ? "report" : "chat" };
  }
  return { page: "home" };
}

const listeners = new Set<() => void>();

/** Client-side navigation that keeps the query string (`?lang=`) out of the way. */
export function navigate(path: string, options: { replace?: boolean } = {}): void {
  if (path === window.location.pathname) return;
  if (options.replace) window.history.replaceState(null, "", path);
  else window.history.pushState(null, "", path);
  listeners.forEach((listener) => listener());
  if (!options.replace) window.scrollTo(0, 0);
}

export function useRoute(): Route {
  const [route, setRoute] = useState<Route>(() => parseRoute(window.location.pathname));
  useEffect(() => {
    const update = () => setRoute(parseRoute(window.location.pathname));
    listeners.add(update);
    window.addEventListener("popstate", update);
    return () => {
      listeners.delete(update);
      window.removeEventListener("popstate", update);
    };
  }, []);
  return route;
}

/** onClick for in-app links: plain clicks navigate in place, modified clicks behave as usual. */
export function linkTo(path: string) {
  return (event: React.MouseEvent<HTMLAnchorElement>) => {
    if (event.defaultPrevented || event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey) return;
    event.preventDefault();
    navigate(path);
  };
}
