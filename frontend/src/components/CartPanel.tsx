import { ArrowUpRight, ShoppingBag } from "lucide-react";
import { money } from "../lib/format";
import { useI18n } from "../lib/i18n";
import type { Cart, StoreCard } from "../lib/types";
import { ProductThumb } from "./ProductThumb";

export function CartPanel({ cart, store }: { cart: Cart; store: StoreCard }) {
  const { t, lang } = useI18n();
  const host = store.host.replace(/^www\./, "");
  return (
    <section className="cart" aria-label={t.cart.title}>
      <h3 className="cart__title">
        <ShoppingBag size={15} aria-hidden />
        {t.cart.title}
        {cart.item_count > 0 && <span className="cart__count">{cart.item_count}</span>}
      </h3>
      {cart.items.length === 0 ? (
        <p className="cart__empty">{t.cart.empty}</p>
      ) : (
        <>
          <ul className="cart__items">
            {cart.items.map((item) => (
              <li key={item.variant_id}>
                <ProductThumb image={item.image} title={item.title} width={120} />
                <span className="cart__name">
                  {item.title}
                  <small>
                    {item.variant_title !== "Default" ? `${item.variant_title} · ` : ""}
                    {t.cart.qty(item.quantity)}
                  </small>
                </span>
                <span className="cart__price">{money(item.unit_price * item.quantity, cart.currency, lang)}</span>
              </li>
            ))}
          </ul>
          <p className="cart__total">
            <span>{t.cart.subtotal}</span>
            <strong>{money(cart.subtotal, cart.currency, lang)}</strong>
          </p>
          {cart.checkout_url ? (
            <>
              <a className="btn btn--primary btn--block" href={cart.checkout_url} target="_blank" rel="noreferrer nofollow">
                {t.cart.checkout(host)}
                <ArrowUpRight size={15} aria-hidden />
              </a>
              <p className="cart__note">{t.cart.note}</p>
            </>
          ) : (
            <p className="cart__note">{t.cart.demo}</p>
          )}
        </>
      )}
    </section>
  );
}
