import { ArrowUpRight, Check } from "lucide-react";
import { useI18n } from "../lib/i18n";
import type { AppConfig } from "../lib/types";
import { SITE } from "../site";

/** Which company's models are answering, judged from the model's name. */
function providerOf(model: string | undefined): string | null {
  if (!model) return null;
  if (/^(gpt|chatgpt|o\d)/i.test(model)) return "OpenAI";
  if (/^claude/i.test(model)) return "Anthropic";
  return null;
}

export function Privacy({ config }: { config: AppConfig | null }) {
  const { t } = useI18n();
  const p = t.privacy;
  const days = config?.retention_days ?? 30;
  const provider = providerOf(config?.agent_model) ?? p.providerUnknown;

  return (
    <main className="doc doc--text">
      <header className="doc__head">
        <p className="eyebrow">{p.eyebrow}</p>
        <h1 className="how__title">{p.title}</h1>
        <p className="doc__date">{p.updated}</p>
      </header>

      <ul className="short">
        {p.short(days).map((line) => (
          <li key={line}>
            <span className="short__tick" aria-hidden>
              <Check size={12} strokeWidth={3.5} />
            </span>
            {line}
          </li>
        ))}
      </ul>

      <section className="policy">
        <h2>{p.sendsTitle}</h2>
        <ul className="bullets">
          {p.sends.map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>

        <h2>{p.cannotTitle}</h2>
        <p>{p.cannot}</p>

        <h2>{p.keepsTitle}</h2>
        <ul className="bullets">
          {p.keeps(days).map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>

        <h2>{p.othersTitle}</h2>
        <ul className="bullets">
          {p.others(provider).map((line) => (
            <li key={line}>{line}</li>
          ))}
        </ul>

        <h2>{p.siteTitle}</h2>
        <p>{p.site}</p>

        <h2>{p.policyTitle}</h2>
        <p>{p.policy}</p>

        <h2>{p.contactTitle}</h2>
        <p>{p.contact}</p>
        <a className="textlink" href={`${SITE.github}/issues`} target="_blank" rel="noreferrer">
          {p.contactCta}
          <ArrowUpRight size={15} aria-hidden />
        </a>
      </section>
    </main>
  );
}
