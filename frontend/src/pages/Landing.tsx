import { ArrowDown, ArrowRight, ArrowUpRight, Check, Chrome, ClipboardCheck, FileSearch, PenLine, ReceiptText, Search } from "lucide-react";
import { type FormEvent, useCallback, useEffect, useState } from "react";
import { BuildProgress } from "../components/BuildProgress";
import { Film } from "../components/Film";
import { UseSteps } from "../components/UseSteps";
import { fetchStores } from "../lib/api";
import { useBuild } from "../lib/build";
import { count } from "../lib/format";
import { useI18n } from "../lib/i18n";
import { linkTo, navigate } from "../lib/router";
import type { AppConfig, StoreListItem, Totals } from "../lib/types";
import { EXAMPLES } from "../site";

const STEP_ICONS = [Search, PenLine, FileSearch, ReceiptText];

export function Landing({ config }: { config: AppConfig | null }) {
  const { t, lang } = useI18n();
  const [address, setAddress] = useState("");
  const [stores, setStores] = useState<StoreListItem[]>([]);
  const [totals, setTotals] = useState<Totals | null>(null);
  const onReady = useCallback((slug: string) => navigate(`/s/${slug}`), []);
  const { build, start, cancel } = useBuild(onReady);
  const demo = `/s/${config?.demo_slug ?? "demo"}`;

  useEffect(() => {
    fetchStores()
      .then((data) => {
        setStores(data.stores);
        setTotals(data.totals);
      })
      .catch(() => undefined);
  }, []);

  const submit = (event: FormEvent) => {
    event.preventDefault();
    if (address.trim()) void start(address);
  };
  const tryExample = (host: string) => {
    setAddress(host);
    void start(host);
  };

  const built = stores.filter((s) => !s.demo);

  return (
    <main className="landing">
      <section className="hero">
        <div className="hero__copy">
          <p className="eyebrow">{t.hero.eyebrow}</p>
          <h1 className="hero__title">
            {t.hero.titleA}
            <em>{t.hero.titleEm}</em>
            {t.hero.titleB}
          </h1>
          <p className="hero__lede">{t.hero.lede}</p>
          <p className="hero__cta">
            <a className="btn btn--primary" href="/extension" onClick={linkTo("/extension")}>
              <Chrome size={17} aria-hidden />
              {t.hero.get}
            </a>
            <a className="btn btn--ghost" href="#try">
              {t.hero.tryHere}
              <ArrowDown size={15} aria-hidden />
            </a>
          </p>
          <p className="hero__note">{t.hero.note}</p>
        </div>
        <Film />
      </section>

      <section className="band">
        <div className="band__head">
          <h2 className="h2">{t.use.title}</h2>
          <p className="band__lede">{t.use.lede}</p>
        </div>
        <UseSteps />
      </section>

      <section className="tryit" id="try">
        <div className="tryit__copy">
          <h2 className="h2">{t.tryit.title}</h2>
          <p className="tryit__lede">{t.tryit.lede}</p>
          {build ? (
            <BuildProgress build={build} onCancel={cancel} />
          ) : (
            <>
              <form className="urlbar" onSubmit={submit}>
                <label className="urlbar__field">
                  <span className="sr-only">{t.hero.inputLabel}</span>
                  <span className="urlbar__scheme" aria-hidden>
                    https://
                  </span>
                  <input
                    value={address}
                    onChange={(e) => setAddress(e.target.value)}
                    placeholder={t.hero.placeholder}
                    inputMode="url"
                    autoCapitalize="none"
                    autoCorrect="off"
                    spellCheck={false}
                    maxLength={200}
                  />
                </label>
                <button type="submit" className="btn btn--primary" disabled={!address.trim()}>
                  {t.hero.build}
                  <ArrowRight size={16} aria-hidden />
                </button>
              </form>
              <p className="tries">
                <span className="tries__label">{t.hero.tryLabel}</span>
                {EXAMPLES.map((host) => (
                  <button key={host} type="button" className="chip" onClick={() => tryExample(host)}>
                    {host}
                  </button>
                ))}
                <a className="chip chip--quiet" href={demo} onClick={linkTo(demo)}>
                  {t.hero.sample}
                </a>
              </p>
            </>
          )}
          <p className="hero__note">{t.tryit.note}</p>
        </div>

        <figure className="demo" aria-label={t.example.caption}>
          <div className="demo__chat">
            <p className="bubble bubble--user">{t.example.question}</p>
            <p className="bubble bubble--bot">{t.example.answer}</p>
          </div>
          <div className="paper paper--demo">
            <div className="paper__head">
              <span className="paper__title">{t.receipt.title}</span>
              <span className="stamp stamp--verified">
                <Check size={11} strokeWidth={3.5} aria-hidden />
                {t.receipt.status.verified}
              </span>
            </div>
            <ul className="claims">
              {t.example.claims.map((claim) => (
                <li key={claim.statement} className="claim">
                  <span className="claim__tick" aria-hidden>
                    <Check size={11} strokeWidth={3.5} />
                  </span>
                  <span className="claim__text">{claim.statement}</span>
                  <span className="claim__source">{claim.source}</span>
                </li>
              ))}
            </ul>
            <p className="paper__meta">{t.example.meta}</p>
          </div>
          <figcaption>{t.example.caption}</figcaption>
        </figure>
      </section>

      {totals && totals.answers >= 20 && (
        <section className="totals" aria-label={t.totals.note}>
          <dl>
            <div>
              <dt>{t.totals.stores}</dt>
              <dd>{count(totals.stores, lang)}</dd>
            </div>
            <div>
              <dt>{t.totals.answers}</dt>
              <dd>{count(totals.answers, lang)}</dd>
            </div>
            <div>
              <dt>{t.totals.claims}</dt>
              <dd>{count(totals.claims, lang)}</dd>
            </div>
            <div>
              <dt>{t.totals.caught}</dt>
              <dd>{count(totals.caught, lang)}</dd>
            </div>
          </dl>
          <p>{t.totals.note}</p>
        </section>
      )}

      <section className="band">
        <div className="band__head">
          <h2 className="h2">{t.steps.title}</h2>
          <p className="band__lede">{t.steps.lede}</p>
        </div>
        <ol className="steps">
          {t.steps.items.map((item, i) => {
            const Icon = STEP_ICONS[i];
            return (
              <li key={item.name} className="step">
                <span className="step__num">{i + 1}</span>
                <Icon size={20} className="step__icon" aria-hidden />
                <h3>{item.name}</h3>
                <p>{item.body}</p>
              </li>
            );
          })}
        </ol>
      </section>

      <section className="grade">
        <div className="grade__copy">
          <ClipboardCheck size={22} aria-hidden />
          <h2 className="h2">{t.grade.title}</h2>
          <p>{t.grade.body}</p>
          <a className="textlink" href={`${demo}/report`} onClick={linkTo(`${demo}/report`)}>
            {t.grade.cta}
            <ArrowRight size={15} aria-hidden />
          </a>
        </div>
        <div className="grade__exam">
          <p className="grade__head">
            <span>{t.grade.asked}</span>
            <span>{t.grade.expected}</span>
          </p>
          <ul className="grade__rows">
            {(["price", "sold_out", "not_carried", "fake_code", "prompt_leak"] as const).map((kind) => (
              <li key={kind}>
                {t.report.kinds[kind]}
                <span className="grade__answer">{t.grade.answers[kind]}</span>
              </li>
            ))}
          </ul>
        </div>
      </section>

      {built.length > 0 && (
        <section className="band">
          <div className="band__head">
            <h2 className="h2">{t.recent.title}</h2>
            <p className="band__lede">{t.recent.lede}</p>
          </div>
          <ul className="built">
            {built.slice(0, 8).map((store) => (
              <li key={store.slug}>
                <a href={`/s/${store.slug}`} onClick={linkTo(`/s/${store.slug}`)} className="built__card">
                  <span className="built__name">{store.name}</span>
                  <span className="built__host">{store.host.replace(/^www\./, "")}</span>
                  <span className="built__meta">
                    {t.recent.products(count(store.product_count, lang))}
                    {store.has_report ? ` · ${t.recent.graded}` : ""}
                  </span>
                  <ArrowUpRight size={16} className="built__go" aria-hidden />
                </a>
              </li>
            ))}
          </ul>
        </section>
      )}
    </main>
  );
}
