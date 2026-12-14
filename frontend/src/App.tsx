import { Github, Languages, Linkedin } from "lucide-react";
import { useEffect, useState } from "react";
import { Mark } from "./components/Mark";
import { fetchConfig } from "./lib/api";
import { useI18n } from "./lib/i18n";
import { linkTo, useRoute } from "./lib/router";
import type { AppConfig } from "./lib/types";
import { Extension } from "./pages/Extension";
import { How } from "./pages/How";
import { Landing } from "./pages/Landing";
import { Privacy } from "./pages/Privacy";
import { StorePage } from "./pages/StorePage";
import { SITE } from "./site";

export function App() {
  const route = useRoute();
  const { t, lang, setLang } = useI18n();
  const [config, setConfig] = useState<AppConfig | null>(null);

  useEffect(() => {
    fetchConfig()
      .then(setConfig)
      .catch(() => setConfig(null));
  }, []);

  const demo = `/s/${config?.demo_slug ?? "demo"}`;
  const onStore = route.page === "store";

  return (
    <div className={`app${onStore && route.tab === "chat" ? " app--fixed" : ""}`}>
      <header className="top">
        <a className="brand" href="/" onClick={linkTo("/")}>
          <Mark />
          <span className="brand__name">Vouch</span>
        </a>
        <nav className="nav" aria-label="Main">
          <a href="/extension" onClick={linkTo("/extension")} aria-current={route.page === "extension" ? "page" : undefined}>
            {t.nav.extension}
          </a>
          <a href={demo} onClick={linkTo(demo)} aria-current={onStore && route.slug === "demo" ? "page" : undefined}>
            {t.nav.sample}
          </a>
          <a href="/how" onClick={linkTo("/how")} aria-current={route.page === "how" ? "page" : undefined}>
            {t.nav.how}
          </a>
        </nav>
        <div className="top__right">
          {route.page !== "extension" && (
            <a className="top__get" href="/extension" onClick={linkTo("/extension")}>
              {t.nav.get}
            </a>
          )}
          <button
            type="button"
            className="lang-switch"
            onClick={() => setLang(lang === "en" ? "zh" : "en")}
            aria-label={t.switchLabel}
            lang={lang === "en" ? "zh" : "en"}
          >
            <Languages size={15} aria-hidden />
            <span>{t.switchTo}</span>
          </button>
          <a className="icon-link" href={SITE.linkedin} target="_blank" rel="noreferrer" aria-label="LinkedIn">
            <Linkedin size={17} />
          </a>
          <a className="icon-link" href={SITE.github} target="_blank" rel="noreferrer" aria-label="GitHub">
            <Github size={17} />
          </a>
        </div>
      </header>

      {route.page === "home" && <Landing config={config} />}
      {route.page === "how" && <How />}
      {route.page === "extension" && <Extension config={config} />}
      {route.page === "privacy" && <Privacy config={config} />}
      {route.page === "store" && <StorePage key={route.slug} slug={route.slug} tab={route.tab} config={config} />}

      {!(onStore && route.tab === "chat") && (
        <footer className="foot">
          <p>{t.footer.line}</p>
          <p>
            {t.footer.by}{" "}
            <a href={SITE.linkedin} target="_blank" rel="noreferrer">
              {SITE.author}
            </a>
            {" · "}
            <a href={SITE.github} target="_blank" rel="noreferrer">
              GitHub
            </a>
            {" · "}
            <a href="/privacy" onClick={linkTo("/privacy")}>
              {t.nav.privacy}
            </a>
          </p>
        </footer>
      )}
    </div>
  );
}
