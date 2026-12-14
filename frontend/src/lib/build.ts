import { useCallback, useRef, useState } from "react";
import { ApiError, postStream } from "./api";
import type { BuildState } from "./types";

/** Starts a store build and tracks its progress events. */
export function useBuild(onReady: (slug: string) => void) {
  const [build, setBuild] = useState<BuildState | null>(null);
  const abort = useRef<AbortController | null>(null);

  const cancel = useCallback(() => {
    abort.current?.abort();
    abort.current = null;
    setBuild(null);
  }, []);

  const start = useCallback(
    async (address: string) => {
      const host = address
        .trim()
        .replace(/^https?:\/\//i, "")
        .replace(/\/.*$/, "")
        .toLowerCase();
      if (!host) return;
      abort.current?.abort();
      const controller = new AbortController();
      abort.current = controller;
      setBuild({ host, stage: "connect", products: 0, policies: null, indexed: 0, total: 0 });
      const fail = (code: string, message: string) =>
        setBuild((b) => (b ? { ...b, stage: "error", error: { code, message } } : b));
      let finished = false;
      try {
        await postStream(
          "/api/stores",
          { url: address.trim() },
          (event, data) => {
            if (event === "stage") {
              // "details" (name and currency) is quick and folded into the catalog step.
              const stage = data.stage === "details" ? "catalog" : data.stage;
              setBuild((b) => (b ? { ...b, stage, total: data.total ?? b.total } : b));
            } else if (event === "progress") {
              setBuild((b) => {
                if (!b) return b;
                if (data.stage === "catalog") return { ...b, products: data.count };
                if (data.stage === "policies") return { ...b, policies: data.found };
                if (data.stage === "index") return { ...b, indexed: data.done, total: data.total };
                return b;
              });
            } else if (event === "ready") {
              finished = true;
              setBuild((b) => (b ? { ...b, stage: "ready", slug: data.slug } : b));
              // Let the last step be seen as done before the page changes.
              window.setTimeout(() => onReady(data.slug), data.cached ? 0 : 650);
            } else if (event === "error") {
              finished = true;
              fail(data.code, data.message);
            }
          },
          controller.signal,
        );
        if (!finished && !controller.signal.aborted) fail("network", "");
      } catch (error) {
        if (controller.signal.aborted) return;
        if (error instanceof ApiError) fail(error.code, error.message);
        else fail("network", "");
      }
    },
    [onReady],
  );

  return { build, start, cancel };
}
