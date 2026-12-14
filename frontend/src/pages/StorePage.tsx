import { ArrowLeft, ArrowUpRight, Check, Loader2, Minus, ReceiptText, ShoppingBag, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useState } from "react";
import { CartPanel } from "../components/CartPanel";
import { Chat } from "../components/Chat";
import { Receipt } from "../components/Receipt";
import { ReportCard } from "../components/ReportCard";
import { ApiError, fetchStore } from "../lib/api";
import { useChat } from "../lib/chat";
import { count } from "../lib/format";
import { ago, useI18n } from "../lib/i18n";
import { linkTo } from "../lib/router";
import type { AppConfig, ReportSummary, StoreCard } from "../lib/types";

interface Props {
  slug: string;
  tab: "chat" | "report";
  config: AppConfig | null;
}

export function StorePage({ slug, tab, config }: Props) {
  const { t } = useI18n();
  const [store, setStore] = useState<StoreCard | null>(null);
  const [missing, setMissing] = useState(false);

  useEffect(() => {
    let alive = true;
    fetchStore(slug)
      .then((card) => alive && setStore(card))
      .catch((error) => alive && setMissing(error instanceof ApiError));
    return () => {
      alive = false;
    };
  }, [slug]);

  const onSummary = useCallback(
    (report: ReportSummary) => setStore((current) => (current ? { ...current, report } : current)),
    [],
  );

  if (missing) {
    return (
      <main className="blank">
        <h1 className="h2">{t.store.missing}</h1>
        <p>{t.store.missingBody}</p>
        <a className="btn btn--primary" href="/" onClick={linkTo("/")}>
          {t.store.buildIt}
        </a>
      </main>
    );
  }
  if (!store) {
    return (
      <main className="blank" aria-busy>
        <Loader2 size={22} className="spin" aria-hidden />
        <p>{t.store.loading}</p>
      </main>
    );
  }
  return <Loaded store={store} tab={tab} config={config} onSummary={onSummary} />;
}

interface LoadedProps {
  store: StoreCard;
  tab: "chat" | "report";
  config: AppConfig | null;
  onSummary: (summary: ReportSummary) => void;
}

function Loaded({ store, tab, config, onSummary }: LoadedProps) {
  const { t, lang } = useI18n();
  const chat = useChat(store.slug, store.currency, lang);
  const [picked, setPicked] = useState<number | null>(null);
  const [sheet, setSheet] = useState<"receipt" | "cart" | null>(null);

  const answered = useMemo(() => chat.turns.filter((turn) => turn.receipt), [chat.turns]);
  // The side panel shows the receipt the visitor picked, else the latest one.
  const current = answered.find((turn) => turn.id === picked) ?? answered[answered.length - 1] ?? null;
  const number = current ? chat.turns.findIndex((turn) => turn.id === current.id) + 1 : 0;

  // A new answer takes over the panel.
  useEffect(() => setPicked(null), [answered.length]);

  const base = `/s/${store.slug}`;
  const host = store.host.replace(/^www\./, "");
  const f = t.store.facts;
  const partial = store.product_total !== null && store.product_total > store.product_count;
  const policy = (topic: "returns" | "shipping") => {
    const found = topic in store.policies;
    return (
      <li className={found ? "fact fact--yes" : "fact fact--no"}>
        {found ? <Check size={12} strokeWidth={3} aria-hidden /> : <Minus size={12} strokeWidth={3} aria-hidden />}
        {f[topic]}
        {!found && <span className="sr-only"> ({f.missingPolicy})</span>}
      </li>
    );
  };

  return (
    <main className={`storepage storepage--${tab}`}>
      <header className="shead">
        <div className="shead__row">
          <a className="shead__back" href="/" onClick={linkTo("/")} aria-label={t.store.back}>
            <ArrowLeft size={16} />
          </a>
          <div className="shead__id">
            <h1 className="shead__name">{store.name}</h1>
            {store.demo ? (
              <span className="shead__host">{t.nav.sample}</span>
            ) : (
              <a className="shead__host" href={`https://${store.host}`} target="_blank" rel="noreferrer nofollow">
                {host}
                <ArrowUpRight size={12} aria-hidden />
              </a>
            )}
          </div>
          <nav className="tabs" aria-label={store.name}>
            <a href={base} onClick={linkTo(base)} aria-current={tab === "chat" ? "page" : undefined}>
              {t.store.tabs.chat}
            </a>
            <a href={`${base}/report`} onClick={linkTo(`${base}/report`)} aria-current={tab === "report" ? "page" : undefined}>
              {t.store.tabs.report}
              {store.report && (
                <span className="tabs__score">
                  {store.report.passed}/{store.report.graded}
                </span>
              )}
            </a>
          </nav>
        </div>
        <div className="shead__row shead__row--facts">
          <ul className="facts">
            <li className="fact">
              {partial
                ? f.partial(count(store.product_count, lang), count(store.product_total!, lang))
                : f.products(count(store.product_count, lang))}
            </li>
            <li className="fact">{f.variants(count(store.variant_count, lang))}</li>
            <li className="fact">{f.currency(store.currency)}</li>
            {policy("returns")}
            {policy("shipping")}
            {!store.demo && <li className="fact">{f.read(ago(store.built_at, t))}</li>}
          </ul>
          <p className="shead__note">{store.demo ? t.store.demoNote : t.store.unofficial(store.name)}</p>
        </div>
      </header>

      {tab === "report" ? (
        <ReportCard store={store} config={config} onSummary={onSummary} />
      ) : (
        <div className="workspace">
          <Chat
            store={store}
            config={config}
            turns={chat.turns}
            busy={chat.busy}
            turnsLeft={chat.turnsLeft}
            selectedId={current?.id ?? null}
            onSelect={(id) => {
              setPicked(id);
              setSheet("receipt");
            }}
            onSend={(message) => void chat.send(message)}
            onReset={chat.reset}
          />
          <aside className={`side${sheet ? ` side--${sheet}` : ""}`}>
            <button type="button" className="side__close" onClick={() => setSheet(null)} aria-label={t.receipt.close}>
              <X size={18} />
            </button>
            <div className="side__receipt">
              <Receipt turn={current} number={number} store={store} />
            </div>
            <div className="side__cart">
              <CartPanel cart={chat.cart} store={store} />
            </div>
          </aside>
          {sheet && <button type="button" className="scrim" onClick={() => setSheet(null)} aria-label={t.receipt.close} />}
          <div className="dock">
            <button type="button" onClick={() => setSheet("receipt")} disabled={!current}>
              <ReceiptText size={15} aria-hidden />
              {t.receipt.title}
            </button>
            <button type="button" onClick={() => setSheet("cart")}>
              <ShoppingBag size={15} aria-hidden />
              {t.cart.title}
              {chat.cart.item_count > 0 && <span className="cart__count">{chat.cart.item_count}</span>}
            </button>
          </div>
        </div>
      )}
    </main>
  );
}
