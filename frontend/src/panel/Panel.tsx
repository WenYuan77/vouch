import { ClipboardCheck, Ellipsis, Info, Loader2, MousePointerClick, ReceiptText, RotateCcw, ShieldCheck, ShoppingBag, Store, X } from "lucide-react";
import { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { BuildProgress } from "../components/BuildProgress";
import { CartPanel } from "../components/CartPanel";
import { Chat } from "../components/Chat";
import { Mark } from "../components/Mark";
import { ProductThumb } from "../components/ProductThumb";
import { Receipt } from "../components/Receipt";
import { API_BASE, fetchConfig, fetchProduct, fetchStore } from "../lib/api";
import { useBuild } from "../lib/build";
import { useChat } from "../lib/chat";
import { money } from "../lib/format";
import { errorText, useI18n } from "../lib/i18n";
import type { AppConfig, Product, StoreCard } from "../lib/types";
import { placeOf, slugOf, watchTab } from "./tab";

const DEMO = "demo";
/** The website: the report card, the explanation and the privacy page live there. */
const site = (path: string) => `${API_BASE}${path}`;

export function Panel() {
  const { t } = useI18n();
  const [config, setConfig] = useState<AppConfig | null>(null);
  const [url, setUrl] = useState<string | null | undefined>(undefined); // undefined: not asked yet
  const [store, setStore] = useState<StoreCard | null>(null);
  const [builtFor, setBuiltFor] = useState<string | null>(null); // what `store` was loaded for
  const [sample, setSample] = useState(false);
  const [failed, setFailed] = useState(false);

  useEffect(() => {
    fetchConfig()
      .then(setConfig)
      .catch(() => setConfig(null));
  }, []);
  useEffect(() => watchTab(setUrl), []);

  const place = useMemo(() => placeOf(url ?? null), [url]);
  const wanted = sample ? DEMO : place ? slugOf(place.host) : null;

  // A new store in the tab (or the sample store) means a new assistant. A tab
  // whose address can no longer be seen keeps the store it had.
  const current = useRef<string | null>(null);
  const open = useCallback((slug: string) => {
    const asked = current.current;
    fetchStore(slug)
      .then((card) => {
        if (current.current !== asked) return; // the tab has moved on meanwhile
        setStore(card);
        setBuiltFor(asked);
      })
      .catch(() => setFailed(true));
  }, []);
  const { build, start, cancel } = useBuild(open);

  useEffect(() => {
    if (!wanted || wanted === current.current) return;
    current.current = wanted;
    setStore(null);
    setFailed(false);
    if (wanted === DEMO) {
      cancel();
      open(DEMO);
    } else {
      void start(slugOf(place!.host));
    }
  }, [wanted, place, start, cancel, open]);

  const retry = () => {
    setFailed(false);
    if (place) {
      current.current = slugOf(place.host);
      void start(slugOf(place.host));
    }
  };
  const trySample = () => setSample(true);
  const leaveSample = () => {
    current.current = null;
    setStore(null);
    setBuiltFor(null);
    setSample(false);
  };

  if (store && builtFor === wanted) {
    return (
      <Assistant
        key={store.slug}
        store={store}
        config={config}
        handle={sample ? null : (place?.handle ?? null)}
        onLeaveSample={sample ? leaveSample : null}
      />
    );
  }
  // The tab moved somewhere the extension cannot see: stay with the last store.
  if (store && !wanted) {
    return <Assistant key={store.slug} store={store} config={config} handle={null} moved onLeaveSample={null} />;
  }

  const host = place?.host.replace(/^www\./, "") ?? "";
  return (
    <div className="app app--fixed pnl">
      <header className="pnl__bar">
        <Mark size={22} />
        <span className="pnl__brand">Vouch</span>
      </header>
      <main className="pnl__stage">
        {url === undefined ? (
          <Loader2 size={20} className="spin" aria-hidden />
        ) : place && build && build.stage !== "error" && !failed ? (
          <BuildProgress build={build} onCancel={cancel} />
        ) : place && (build?.stage === "error" || failed) ? (
          <Notice
            icon={<Store size={20} aria-hidden />}
            title={t.panel.failedTitle(host)}
            body={errorText(t, build?.error?.code, build?.error?.message)}
            actions={
              <>
                <button type="button" className="btn btn--primary" onClick={trySample}>
                  {t.panel.trySample}
                </button>
                <button type="button" className="btn btn--ghost" onClick={retry}>
                  {t.panel.retry}
                </button>
              </>
            }
          />
        ) : url === null ? (
          <Notice
            icon={<MousePointerClick size={20} aria-hidden />}
            title={t.panel.idleTitle}
            body={t.panel.idleBody}
            actions={
              <button type="button" className="btn btn--ghost" onClick={trySample}>
                {t.panel.trySample}
              </button>
            }
          />
        ) : (
          <Notice
            icon={<Store size={20} aria-hidden />}
            title={t.panel.unsupportedTitle}
            body={t.panel.unsupportedBody}
            actions={
              <button type="button" className="btn btn--ghost" onClick={trySample}>
                {t.panel.trySample}
              </button>
            }
          />
        )}
      </main>
      <footer className="pnl__foot">
        <a href={site("/how")} target="_blank" rel="noreferrer">
          {t.panel.how}
        </a>
        <a href={site("/privacy")} target="_blank" rel="noreferrer">
          {t.panel.privacy}
        </a>
      </footer>
    </div>
  );
}

function Notice({ icon, title, body, actions }: { icon: React.ReactNode; title: string; body: string; actions: React.ReactNode }) {
  return (
    <div className="pnl__notice">
      <span className="pnl__noticeicon">{icon}</span>
      <h1>{title}</h1>
      <p>{body}</p>
      <div className="pnl__actions">{actions}</div>
    </div>
  );
}

interface AssistantProps {
  store: StoreCard;
  config: AppConfig | null;
  /** Handle of the product page open in the tab, if any. */
  handle: string | null;
  moved?: boolean;
  onLeaveSample: (() => void) | null;
}

function Assistant({ store, config, handle, moved = false, onLeaveSample }: AssistantProps) {
  const { t, lang, setLang } = useI18n();
  const [viewing, setViewing] = useState<Product | null>(null);
  const [picked, setPicked] = useState<number | null>(null);
  const [sheet, setSheet] = useState<"receipt" | "cart" | null>(null);
  const [menu, setMenu] = useState(false);

  // Which product is this page? Only a product the store really has counts.
  useEffect(() => {
    let alive = true;
    setViewing(null);
    if (handle) {
      fetchProduct(store.slug, handle)
        .then((product) => alive && setViewing(product))
        .catch(() => undefined);
    }
    return () => {
      alive = false;
    };
  }, [store.slug, handle]);

  const chat = useChat(store.slug, store.currency, lang, viewing?.handle ?? null);
  const answered = useMemo(() => chat.turns.filter((turn) => turn.receipt), [chat.turns]);
  const current = answered.find((turn) => turn.id === picked) ?? answered[answered.length - 1] ?? null;
  const number = current ? chat.turns.findIndex((turn) => turn.id === current.id) + 1 : 0;
  useEffect(() => setPicked(null), [answered.length]);

  // On a product page the opening suggestions are about that product.
  const shown = useMemo(
    () => (viewing ? { ...store, starters: { ...store.starters, [lang]: t.panel.pageStarters } } : store),
    [store, viewing, lang, t],
  );
  const host = store.host.replace(/^www\./, "");

  return (
    <div className="app app--fixed pnl">
      <header className="pnl__bar">
        <Mark size={22} />
        <div className="pnl__id">
          <span className="pnl__name">{store.name}</span>
          <span className="pnl__host">{store.demo ? t.nav.sample : host}</span>
        </div>
        <button type="button" className="pnl__icon" onClick={() => setLang(lang === "en" ? "zh" : "en")} aria-label={t.switchLabel}>
          {lang === "en" ? "中" : "EN"}
        </button>
        <button type="button" className="pnl__icon" onClick={() => setMenu((open) => !open)} aria-label={t.panel.menu} aria-expanded={menu}>
          {menu ? <X size={16} /> : <Ellipsis size={16} />}
        </button>
        {menu && (
          <nav className="pnl__menu" onClick={() => setMenu(false)}>
            <button type="button" onClick={chat.reset} disabled={chat.busy || chat.turns.length === 0}>
              <RotateCcw size={14} aria-hidden />
              {t.panel.newChat}
            </button>
            <a href={site(`/s/${store.slug}/report`)} target="_blank" rel="noreferrer">
              <ClipboardCheck size={14} aria-hidden />
              {t.panel.report}
            </a>
            <a href={site("/how")} target="_blank" rel="noreferrer">
              <Info size={14} aria-hidden />
              {t.panel.how}
            </a>
            <a href={site("/privacy")} target="_blank" rel="noreferrer">
              <ShieldCheck size={14} aria-hidden />
              {t.panel.privacy}
            </a>
          </nav>
        )}
      </header>

      {(moved || onLeaveSample) && (
        <p className="pnl__banner">
          {moved ? t.panel.moved : t.panel.sampleNote}
          {onLeaveSample && (
            <button type="button" onClick={onLeaveSample}>
              {t.panel.leaveSample}
            </button>
          )}
        </p>
      )}

      <main className="storepage storepage--chat">
        <div className="workspace">
          <Chat
            store={shown}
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
            context={
              viewing && (
                <p className="pnl__viewing">
                  <ProductThumb image={viewing.image} title={viewing.title} width={80} />
                  <span>
                    <small>{t.panel.viewing}</small>
                    {viewing.title}
                  </span>
                  <em>{money(viewing.price_min, store.currency, lang)}</em>
                </p>
              )
            }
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
      </main>
    </div>
  );
}
