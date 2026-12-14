import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, postStream } from "./api";
import type { Cart, Step, Turn } from "./types";

const EMPTY_CART = (currency: string): Cart => ({
  items: [],
  item_count: 0,
  subtotal: 0,
  currency,
  checkout_url: null,
});

function stepFromTool(id: string, name: string, input: Record<string, unknown>): Step {
  switch (name) {
    case "search_products":
      return { key: id, kind: "search", detail: String(input.query ?? ""), done: false };
    case "get_product_details":
      return { key: id, kind: "read", done: false };
    case "get_store_policy":
      return { key: id, kind: "policy", detail: String(input.topic ?? ""), done: false };
    default:
      return { key: id, kind: "cart", done: false };
  }
}

/**
 * One conversation with one store's assistant. Each server-sent event updates
 * the running turn, so the UI can show the work as it happens.
 */
export function useChat(slug: string, currency: string, lang: string, viewing: string | null = null) {
  const [turns, setTurns] = useState<Turn[]>([]);
  const [cart, setCart] = useState<Cart>(() => EMPTY_CART(currency));
  const [busy, setBusy] = useState(false);
  const [turnsLeft, setTurnsLeft] = useState<number | null>(null);
  const conversation = useRef<string | null>(null);
  const nextId = useRef(1);
  const abort = useRef<AbortController | null>(null);
  // The product page open in the customer's tab (browser extension only). Read
  // when a message is sent, so it is always the page they are on at that moment.
  const page = useRef(viewing);
  page.current = viewing;

  const reset = useCallback(() => {
    abort.current?.abort();
    conversation.current = null;
    setTurns([]);
    setCart(EMPTY_CART(currency));
    setBusy(false);
    setTurnsLeft(null);
  }, [currency]);

  // A different store is a different conversation.
  useEffect(() => reset, [slug, reset]);

  const send = useCallback(
    async (message: string) => {
      const text = message.trim();
      if (!text || busy) return;
      const id = nextId.current++;
      setBusy(true);
      setTurns((all) => [...all, { id, user: text, state: "running", steps: [] }]);

      const patch = (change: (turn: Turn) => Turn) =>
        setTurns((all) => all.map((turn) => (turn.id === id ? change(turn) : turn)));
      const closeSteps = (steps: Step[]) => steps.map((s) => (s.done ? s : { ...s, done: true }));
      const pushStep = (step: Step) => patch((turn) => ({ ...turn, steps: [...closeSteps(turn.steps), step] }));

      const controller = new AbortController();
      abort.current = controller;
      try {
        await postStream(
          "/api/chat",
          { store: slug, message: text, conversation_id: conversation.current, lang, viewing: page.current },
          (event, data) => {
            switch (event) {
              case "meta":
                conversation.current = data.conversation_id;
                break;
              case "node_start":
                if (data.node === "agent") pushStep({ key: `think-${data.t}`, kind: "think", done: false });
                else if (data.node === "check") pushStep({ key: `check-${data.t}`, kind: "check", done: false });
                break;
              case "tool_call":
                pushStep(stepFromTool(data.id, data.name, data.input ?? {}));
                break;
              case "tool_result":
                patch((turn) => ({
                  ...turn,
                  steps: turn.steps.map((s) =>
                    s.key === data.id
                      ? {
                          ...s,
                          done: true,
                          failed: data.is_error,
                          result: data.summary,
                        }
                      : s,
                  ),
                }));
                break;
              case "node_end":
                if (data.node === "check") {
                  patch((turn) => {
                    const steps = turn.steps.map((s) =>
                      s.kind === "check" && !s.done ? { ...s, done: true, result: String(data.claims ?? "") } : s,
                    );
                    if (data.action === "revise") {
                      steps.push({ key: `revise-${data.start_ms}`, kind: "revise", result: String(data.unsupported ?? 1), done: true });
                    }
                    return { ...turn, steps };
                  });
                }
                break;
              case "reply":
                setCart(data.cart);
                patch((turn) => ({
                  ...turn,
                  state: "done",
                  steps: closeSteps(turn.steps),
                  text: data.text,
                  blocked: data.blocked,
                  products: data.products,
                  receipt: data.receipt,
                }));
                break;
              case "done":
                setTurnsLeft(data.turns_left);
                break;
              case "error":
                patch((turn) => ({ ...turn, state: "error", steps: closeSteps(turn.steps), error: data }));
                break;
            }
          },
          controller.signal,
        );
        // A stream that ends without a reply or an error was cut off.
        patch((turn) =>
          turn.state === "running"
            ? { ...turn, state: "error", steps: closeSteps(turn.steps), error: { code: "network", message: "" } }
            : turn,
        );
      } catch (error) {
        if (controller.signal.aborted) return;
        const failure =
          error instanceof ApiError ? { code: error.code, message: error.message } : { code: "network", message: "" };
        patch((turn) => ({ ...turn, state: "error", steps: closeSteps(turn.steps), error: failure }));
      } finally {
        if (abort.current === controller) {
          abort.current = null;
          setBusy(false);
        }
      }
    },
    [busy, slug, lang],
  );

  return { turns, cart, busy, turnsLeft, send, reset };
}
