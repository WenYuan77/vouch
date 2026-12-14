import { ArrowUpRight } from "lucide-react";
import { useEffect, useState } from "react";
import { fetchCalibration } from "../lib/api";
import { count } from "../lib/format";
import { useI18n } from "../lib/i18n";
import type { Calibration } from "../lib/types";
import { SITE } from "../site";

const FLOW = ["search", "draft", "check", "send"] as const;

/** The checker's last offline calibration run, as the server has it on disk. */
function CalibrationPanel() {
  const { t, lang } = useI18n();
  const [data, setData] = useState<Calibration | null>(null);

  useEffect(() => {
    let live = true;
    fetchCalibration()
      .then((result) => live && setData(result))
      .catch(() => undefined);
    return () => {
      live = false;
    };
  }, []);

  if (!data) return null;
  const c = t.how.calibration;
  const date = new Date(data.ran_at).toLocaleDateString(lang === "zh" ? "zh-CN" : "en-US", {
    year: "numeric",
    month: "short",
    day: "numeric",
    timeZone: "UTC",
  });
  return (
    <section className="calib" aria-labelledby="calib-title">
      <div className="calib__head">
        <h2 id="calib-title" className="calib__title">
          {c.title}
        </h2>
        <p className="calib__lede">{c.lede(data.drafts, data.repeats)}</p>
      </div>
      <dl className="calib__figures">
        <div className="calib__figure">
          <dt>{c.caught}</dt>
          <dd>
            <span className="calib__num">{count(data.caught, lang)}</span>
            <span className="calib__of">{c.of(count(data.planted_errors, lang))}</span>
          </dd>
        </div>
        <div className="calib__figure">
          <dt>{c.falseAlarms}</dt>
          <dd>
            <span className="calib__num">{count(data.false_alarms, lang)}</span>
            <span className="calib__of">{c.of(count(data.clean_drafts, lang))}</span>
          </dd>
        </div>
      </dl>
      <p className="calib__note">
        {c.caveat} {data.current ? "" : c.stale}
      </p>
      <p className="calib__meta">
        {data.checker_model} · {c.rules} {data.checker_version} · {date}
      </p>
    </section>
  );
}

export function How() {
  const { t } = useI18n();
  return (
    <main className="how">
      <header className="how__head">
        <p className="eyebrow">{t.how.eyebrow}</p>
        <h1 className="how__title">{t.how.title}</h1>
        <p className="how__lede">{t.how.lede}</p>
      </header>

      <ol className="flow" aria-label={t.steps.title}>
        {FLOW.map((key, i) => (
          <li key={key} className={`flow__node flow__node--${key}`}>
            <span className="flow__num">{i + 1}</span>
            <span className="flow__name">{t.steps.items[i].name}</span>
          </li>
        ))}
      </ol>

      <section className="how__grid">
        {t.how.blocks.map((block) => (
          <article key={block.title} className="how__block">
            <h2>{block.title}</h2>
            <p>{block.body}</p>
          </article>
        ))}
      </section>

      <CalibrationPanel />

      <section className="how__cols">
        <div>
          <h2 className="h3">{t.how.limitsTitle}</h2>
          <ul className="bullets">
            {t.how.limits.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
        </div>
        <div>
          <h2 className="h3">{t.how.stackTitle}</h2>
          <ul className="bullets bullets--plain">
            {t.how.stack.map((line) => (
              <li key={line}>{line}</li>
            ))}
          </ul>
          <a className="textlink" href={SITE.github} target="_blank" rel="noreferrer">
            {t.how.source}
            <ArrowUpRight size={15} aria-hidden />
          </a>
        </div>
      </section>

      <aside className="sibling">
        <div>
          <h2 className="h3">{t.how.sibling}</h2>
          <p>{t.how.siblingBody}</p>
        </div>
        <a className="btn btn--ghost" href={SITE.breakScout} target="_blank" rel="noreferrer">
          {t.how.siblingCta}
          <ArrowUpRight size={15} aria-hidden />
        </a>
      </aside>
    </main>
  );
}
