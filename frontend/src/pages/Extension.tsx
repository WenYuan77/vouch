import { ArrowRight, ArrowUpRight, Check, Chrome, Download, EyeOff } from "lucide-react";
import { UseSteps } from "../components/UseSteps";
import { useI18n } from "../lib/i18n";
import { linkTo } from "../lib/router";
import type { AppConfig } from "../lib/types";
import { SITE } from "../site";

/** What the extension is, how to get it, what it can and cannot see. */
export function Extension({ config }: { config: AppConfig | null }) {
  const { t } = useI18n();
  const e = t.ext;
  const justInstalled = new URLSearchParams(window.location.search).has("installed");

  return (
    <main className="doc">
      {justInstalled && (
        <aside className="welcome">
          <span className="welcome__tick" aria-hidden>
            <Check size={16} strokeWidth={3} />
          </span>
          <div>
            <h2>{e.installedTitle}</h2>
            <p>{e.installedBody}</p>
          </div>
          <a className="btn btn--ghost" href="https://www.allbirds.com/collections/mens" target="_blank" rel="noreferrer">
            {e.installedTry}
            <ArrowUpRight size={15} aria-hidden />
          </a>
        </aside>
      )}

      <header className="doc__head doc__head--split">
        <div>
          <p className="eyebrow">{e.eyebrow}</p>
          <h1 className="how__title">{e.title}</h1>
          <p className="how__lede">{e.lede}</p>
        </div>

        <section className="install" aria-label={e.manualTitle}>
          {SITE.chromeStore ? (
            <>
              <a className="btn btn--primary btn--block" href={SITE.chromeStore} target="_blank" rel="noreferrer">
                <Chrome size={17} aria-hidden />
                {e.add}
              </a>
              <p className="install__note">{e.listed}</p>
            </>
          ) : (
            <>
              <p className="install__status">{e.notListed}</p>
              <h2 className="label">{e.manualTitle}</h2>
              <ol className="install__steps">
                {e.manual.map((line, i) => (
                  <li key={line}>{i === 0 && !config?.extension_zip ? e.manualFromSource : line}</li>
                ))}
              </ol>
              {config?.extension_zip ? (
                <a className="btn btn--primary btn--block" href={SITE.extensionZip} download>
                  <Download size={16} aria-hidden />
                  {e.download}
                </a>
              ) : (
                <a className="btn btn--ghost btn--block" href={`${SITE.github}#the-browser-extension`} target="_blank" rel="noreferrer">
                  {e.fromSource}
                  <ArrowUpRight size={15} aria-hidden />
                </a>
              )}
            </>
          )}
          <p className="install__note">{e.requires}</p>
        </section>
      </header>

      <section className="doc__section">
        <h2 className="h2">{e.useTitle}</h2>
        <UseSteps />
      </section>

      <section className="doc__section asks">
        <div>
          <h2 className="h2">{e.asksTitle}</h2>
          <p className="asks__lede">{e.asksLede}</p>
          <a className="textlink" href="/privacy" onClick={linkTo("/privacy")}>
            {e.privacyLink}
            <ArrowRight size={15} aria-hidden />
          </a>
        </div>
        <div>
          <dl className="asks__list">
            {e.asks.map((ask) => (
              <div key={ask.name}>
                <dt>{ask.name}</dt>
                <dd>{ask.body}</dd>
              </div>
            ))}
          </dl>
          <p className="asks__never">
            <EyeOff size={17} aria-hidden />
            <span>{e.never}</span>
          </p>
        </div>
      </section>

      <section className="how__cols how__cols--even">
        <div>
          <h2 className="h3">{e.worksTitle}</h2>
          <ul className="bullets">
            {e.works.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
        <div>
          <h2 className="h3">{e.wontTitle}</h2>
          <ul className="bullets">
            {e.wont.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
      </section>
    </main>
  );
}
