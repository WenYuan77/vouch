import { AlertCircle, ArrowUp, ArrowUpRight, Check, Loader2, ReceiptText, RotateCcw, ShieldAlert, X } from "lucide-react";
import { type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { money } from "../lib/format";
import { errorText, useI18n } from "../lib/i18n";
import type { Copy } from "../locales/en";
import type { AppConfig, Product, Step, StoreCard, Turn } from "../lib/types";
import { ProductThumb } from "./ProductThumb";

/** Bold and simple lists: the only formatting the assistant is asked to use. */
function RichText({ text }: { text: string }) {
  const inline = (line: string): ReactNode[] =>
    line.split(/(\*\*[^*]+\*\*)/g).map((part, i) =>
      part.startsWith("**") && part.endsWith("**") && part.length > 4 ? <strong key={i}>{part.slice(2, -2)}</strong> : part,
    );
  const blocks: ReactNode[] = [];
  let list: string[] = [];
  const flush = () => {
    if (list.length) {
      blocks.push(
        <ul key={`l${blocks.length}`}>
          {list.map((item, i) => (
            <li key={i}>{inline(item)}</li>
          ))}
        </ul>,
      );
      list = [];
    }
  };
  for (const raw of text.split("\n")) {
    const line = raw.trim();
    if (!line) {
      flush();
      continue;
    }
    const bullet = line.match(/^(?:[-•*]|\d+[.)])\s+(.*)$/);
    if (bullet) list.push(bullet[1]);
    else {
      flush();
      blocks.push(<p key={`p${blocks.length}`}>{inline(line)}</p>);
    }
  }
  flush();
  return <div className="rich">{blocks}</div>;
}

function stepLabel(step: Step, t: Copy): string {
  const s = t.chat.steps;
  switch (step.kind) {
    case "screen":
      return s.screen;
    case "think":
      return s.think;
    case "search":
      return step.done && step.result ? s.searched(step.detail ?? "", step.result) : s.search(step.detail ?? "");
    case "read":
      return step.done && step.result && !step.failed ? s.didRead(step.result) : s.read;
    case "policy":
      return s.policy(t.receipt.sources[step.detail as "returns" | "shipping"]?.toLowerCase() ?? step.detail ?? "");
    case "cart":
      return s.cart;
    case "check":
      return step.done && step.result ? s.checked(Number(step.result)) : s.check;
    case "revise":
      return s.revise(Number(step.result ?? 1));
  }
}

function Steps({ steps }: { steps: Step[] }) {
  const { t } = useI18n();
  // "Thinking" lines are only interesting while they are the current one.
  const visible = steps.filter((s, i) => s.kind !== "think" || (!s.done && i === steps.length - 1));
  return (
    <ol className="trace" aria-live="polite">
      {visible.map((step) => (
        <li key={step.key} className={`trace__step trace__step--${step.kind}${step.done ? " is-done" : ""}`}>
          <span className="trace__icon">
            {step.done ? (
              step.kind === "revise" ? (
                <RotateCcw size={12} strokeWidth={2.5} />
              ) : (
                <Check size={12} strokeWidth={3} />
              )
            ) : (
              <Loader2 size={13} className="spin" />
            )}
          </span>
          <span>{stepLabel(step, t)}</span>
        </li>
      ))}
      {visible.length === 0 && (
        <li className="trace__step">
          <span className="trace__icon">
            <Loader2 size={13} className="spin" />
          </span>
          <span>{t.chat.steps.screen}</span>
        </li>
      )}
    </ol>
  );
}

function ProductCards({ products, currency }: { products: Product[]; currency: string }) {
  const { t, lang } = useI18n();
  if (!products.length) return null;
  return (
    <ul className="pcards">
      {products.map((p) => {
        const body = (
          <>
            <ProductThumb image={p.image} title={p.title} width={320} />
            <span className="pcard__body">
              <span className="pcard__title">{p.title}</span>
              <span className="pcard__price">
                {p.price_max > p.price_min && <span className="pcard__from">{t.chat.from} </span>}
                {money(p.price_min, currency, lang)}
                {p.compare_at && <s>{money(p.compare_at, currency, lang)}</s>}
                {!p.available && <span className="pcard__out">{t.chat.soldOut}</span>}
              </span>
            </span>
            {p.url && <ArrowUpRight size={14} className="pcard__go" aria-label={t.chat.view} />}
          </>
        );
        return (
          <li key={p.handle}>
            {p.url ? (
              <a className="pcard" href={p.url} target="_blank" rel="noreferrer nofollow">
                {body}
              </a>
            ) : (
              <span className="pcard">{body}</span>
            )}
          </li>
        );
      })}
    </ul>
  );
}

function Strip({ turn, selected, onSelect }: { turn: Turn; selected: boolean; onSelect: () => void }) {
  const { t } = useI18n();
  const receipt = turn.receipt!;
  const s = t.chat.strip;
  let label: string;
  let tone: string;
  if (receipt.status === "withheld") [label, tone] = [s.withheld, "bad"];
  else if (receipt.status === "unchecked") [label, tone] = [s.unchecked, "warn"];
  else if (receipt.status === "revised") [label, tone] = [s.revised(receipt.caught.length), "warn"];
  else if (receipt.claims.length === 0) [label, tone] = [s.none, "quiet"];
  else [label, tone] = [s.verified(receipt.claims.length), "ok"];
  const Icon = tone === "bad" ? X : tone === "warn" ? RotateCcw : Check;
  return (
    <button type="button" className={`strip strip--${tone}${selected ? " is-selected" : ""}`} onClick={onSelect} aria-pressed={selected}>
      <span className="strip__icon">
        <Icon size={11} strokeWidth={3.2} />
      </span>
      <span className="strip__label">{label}</span>
      {receipt.flags.length > 0 && <ShieldAlert size={13} className="strip__flag" aria-label={t.receipt.flagged} />}
      <span className="strip__open">
        <ReceiptText size={13} aria-hidden />
        {s.open}
      </span>
    </button>
  );
}

interface ChatProps {
  store: StoreCard;
  config: AppConfig | null;
  turns: Turn[];
  busy: boolean;
  turnsLeft: number | null;
  selectedId: number | null;
  onSelect: (id: number) => void;
  onSend: (message: string) => void;
  onReset: () => void;
  /** Shown just above the message box: the extension's "on this page" line. */
  context?: ReactNode;
}

export function Chat({ store, config, turns, busy, turnsLeft, selectedId, onSelect, onSend, onReset, context }: ChatProps) {
  const { t, lang } = useI18n();
  const [draft, setDraft] = useState("");
  const scroller = useRef<HTMLDivElement>(null);
  const input = useRef<HTMLTextAreaElement>(null);
  const maxChars = config?.limits.max_message_chars ?? 500;
  const full = turnsLeft === 0;
  const starters = store.starters[lang] ?? store.starters.en ?? [];
  const disabled = busy || full || config?.live === false || config?.budget_exhausted === true;

  // Follow the conversation as it grows.
  const last = turns[turns.length - 1];
  useEffect(() => {
    const el = scroller.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
  }, [turns.length, last?.state, last?.steps.length]);

  useEffect(() => {
    const el = input.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 132)}px`;
  }, [draft]);

  const submit = () => {
    const text = draft.trim();
    if (!text || disabled) return;
    setDraft("");
    onSend(text);
  };
  const onKey = (event: KeyboardEvent<HTMLTextAreaElement>) => {
    // Enter sends, except while an input method is still composing a word.
    if (event.key === "Enter" && !event.shiftKey && !event.nativeEvent.isComposing) {
      event.preventDefault();
      submit();
    }
  };

  const notice =
    config?.live === false ? t.errors.no_model : config?.budget_exhausted ? t.errors.budget_exhausted : full ? t.chat.full : null;

  return (
    <section className="chat" aria-label={t.store.tabs.chat}>
      <div className="chat__scroll" ref={scroller}>
        {turns.length === 0 ? (
          <div className="empty">
            <h2 className="empty__title">{t.chat.emptyTitle(store.name)}</h2>
            <p className="empty__body">{t.chat.emptyBody}</p>
            {starters.length > 0 && (
              <div className="starters">
                <p className="label">{t.chat.startersLabel}</p>
                <ul>
                  {starters.map((q) => (
                    <li key={q}>
                      <button type="button" disabled={disabled} onClick={() => onSend(q)}>
                        {q}
                      </button>
                    </li>
                  ))}
                </ul>
              </div>
            )}
            {store.samples.length > 0 && (
              <div className="shelf">
                <p className="label">{t.chat.fromCatalog}</p>
                <ul>
                  {store.samples.slice(0, 6).map((p) => (
                    <li key={p.handle} title={p.title}>
                      <ProductThumb image={p.image} title={p.title} width={200} />
                      <span className="shelf__title">{p.title}</span>
                      <span className="shelf__price">{money(p.price_min, store.currency, lang)}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}
          </div>
        ) : (
          <ol className="turns">
            {turns.map((turn) => (
              <li key={turn.id} className="turn">
                <p className="bubble bubble--user">{turn.user}</p>
                {turn.state === "running" && <Steps steps={turn.steps} />}
                {turn.state === "error" && (
                  <p className="turn__error" role="alert">
                    <AlertCircle size={15} aria-hidden />
                    {errorText(t, turn.error?.code, turn.error?.message)}
                  </p>
                )}
                {turn.state === "done" && turn.receipt && (
                  <div className={`answer${turn.blocked ? " answer--withheld" : ""}`}>
                    <div className="bubble bubble--bot">
                      <RichText text={turn.text ?? ""} />
                    </div>
                    <ProductCards products={turn.products ?? []} currency={store.currency} />
                    <Strip turn={turn} selected={selectedId === turn.id} onSelect={() => onSelect(turn.id)} />
                  </div>
                )}
              </li>
            ))}
          </ol>
        )}
      </div>

      <div className="composer">
        {context}
        {notice && <p className="composer__notice">{notice}</p>}
        <div className="composer__box">
          <textarea
            ref={input}
            rows={1}
            value={draft}
            maxLength={maxChars}
            placeholder={t.chat.placeholder}
            onChange={(e) => setDraft(e.target.value)}
            onKeyDown={onKey}
            disabled={full || config?.live === false}
            aria-label={t.chat.placeholder}
          />
          <button type="button" className="composer__send" onClick={submit} disabled={disabled || !draft.trim()} aria-label={t.chat.send}>
            {busy ? <Loader2 size={17} className="spin" /> : <ArrowUp size={18} strokeWidth={2.4} />}
          </button>
        </div>
        <div className="composer__foot">
          <span>{turnsLeft !== null && turnsLeft > 0 && turnsLeft <= 3 ? t.chat.turnsLeft(turnsLeft) : ""}</span>
          {turns.length > 0 && (
            <button type="button" onClick={onReset} disabled={busy}>
              <RotateCcw size={12} aria-hidden />
              {t.chat.newChat}
            </button>
          )}
        </div>
      </div>
    </section>
  );
}
