import { ArrowUpRight, Check, Minus, RotateCcw, ShieldAlert, X } from "lucide-react";
import { seconds, usd } from "../lib/format";
import { useI18n } from "../lib/i18n";
import type { Copy } from "../locales/en";
import type { Claim, Receipt as ReceiptData, StoreCard, Turn } from "../lib/types";

function sourceLabel(claim: Claim, t: Copy): string | null {
  const source = claim.source;
  if (!source) return null;
  if (source.type === "cart") return t.receipt.sources.cart;
  if (source.type === "store") return t.receipt.sources.store;
  if (source.type === "policy") return t.receipt.sources[source.id as "returns" | "shipping"] ?? source.id ?? null;
  return source.title ?? source.id ?? null;
}

function headline(receipt: ReceiptData, t: Copy): string {
  const h = t.receipt.headline;
  switch (receipt.status) {
    case "revised":
      return h.revised;
    case "withheld":
      return receipt.reason === "leak" ? h.withheldLeak : h.withheldUnsupported;
    case "unchecked":
      return h.unchecked;
    default:
      return h.verified(receipt.claims.length);
  }
}

function ClaimRow({ claim }: { claim: Claim }) {
  const { t } = useI18n();
  const label = sourceLabel(claim, t);
  const url = claim.source?.url;
  return (
    <li className={`claim${claim.supported ? "" : " claim--caught"}`}>
      <span className="claim__tick" aria-hidden>
        {claim.supported ? <Check size={11} strokeWidth={3.5} /> : <X size={11} strokeWidth={3.5} />}
      </span>
      <span className="claim__text">
        <span className="claim__kind">{t.receipt.kinds[claim.kind] ?? claim.kind}</span>
        {claim.statement}
        {!claim.supported && claim.problem && <span className="claim__problem">{claim.problem}</span>}
      </span>
      {claim.supported &&
        label &&
        (url ? (
          <a className="claim__source" href={url} target="_blank" rel="noreferrer nofollow">
            {label}
            <ArrowUpRight size={11} aria-hidden />
          </a>
        ) : (
          <span className="claim__source">{label}</span>
        ))}
    </li>
  );
}

export function Receipt({ turn, number, store }: { turn: Turn | null; number: number; store: StoreCard }) {
  const { t } = useI18n();
  const receipt = turn?.receipt;
  if (!turn || !receipt) {
    return (
      <div className="paper paper--empty">
        <div className="paper__head">
          <span className="paper__title">{t.receipt.title}</span>
        </div>
        <p className="paper__empty">{t.receipt.empty}</p>
      </div>
    );
  }
  const status =
    receipt.status === "pending"
      ? "unchecked"
      : receipt.status === "verified" && receipt.claims.length === 0
        ? "none"
        : receipt.status;
  const StampIcon = status === "verified" ? Check : status === "withheld" ? X : status === "none" ? Minus : RotateCcw;
  const prices = receipt.prices;
  const priceCount = prices ? prices.matched.length + prices.unmatched.length : 0;
  const lookups = receipt.tools.reduce<Record<string, number>>((acc, tool) => {
    acc[tool.name] = (acc[tool.name] ?? 0) + 1;
    return acc;
  }, {});

  return (
    <article className="paper" aria-label={t.receipt.title}>
      <div className="paper__head">
        <span className="paper__title">{t.receipt.title}</span>
        <span className="paper__no">{t.receipt.number(number)}</span>
        <span className={`stamp stamp--${status}`}>
          <StampIcon size={11} strokeWidth={3.5} aria-hidden />
          {t.receipt.status[status]}
        </span>
      </div>
      <p className="paper__store">{store.host.replace(/^www\./, "")}</p>
      <p className="paper__q">“{turn.user}”</p>
      <p className="paper__headline">{headline(receipt, t)}</p>

      {receipt.flags.length > 0 && (
        <p className="paper__flag">
          <ShieldAlert size={13} aria-hidden />
          {t.receipt.flagged}
        </p>
      )}

      {receipt.claims.length > 0 && (
        <section>
          <h3 className="paper__label">
            {t.receipt.claims}
            <span>{receipt.claims.length}</span>
          </h3>
          <ul className="claims">
            {receipt.claims.map((claim, i) => (
              <ClaimRow key={i} claim={claim} />
            ))}
          </ul>
        </section>
      )}

      {receipt.caught.length > 0 && (
        <section>
          <h3 className="paper__label paper__label--caught">
            {t.receipt.caught}
            <span>{receipt.caught.length}</span>
          </h3>
          <ul className="claims">
            {receipt.caught.map((claim, i) => (
              <ClaimRow key={i} claim={claim} />
            ))}
          </ul>
        </section>
      )}

      <dl className="paper__lines">
        {prices && priceCount > 0 && (
          <div>
            <dt>{t.receipt.prices}</dt>
            <dd className={prices.unmatched.length ? "is-warn" : ""}>
              {prices.unmatched.length ? t.receipt.pricesBad(prices.unmatched.length) : t.receipt.pricesOk(priceCount)}
            </dd>
          </div>
        )}
        {receipt.tools.length > 0 && (
          <div>
            <dt>{t.receipt.lookups}</dt>
            <dd>
              {Object.entries(lookups)
                .map(([name, n]) => `${t.receipt.tools[name as keyof Copy["receipt"]["tools"]] ?? name}${n > 1 ? ` ×${n}` : ""}`)
                .join(" · ")}
            </dd>
          </div>
        )}
        <div>
          <dt>{t.receipt.time}</dt>
          <dd>{seconds(receipt.latency_ms)}</dd>
        </div>
        <div>
          <dt>{t.receipt.cost}</dt>
          <dd>{usd(receipt.cost_usd)}</dd>
        </div>
      </dl>
      <p className="paper__foot">{t.receipt.foot}</p>
    </article>
  );
}
