import { Play } from "lucide-react";
import { useState } from "react";
import { useI18n } from "../lib/i18n";
import { SITE } from "../site";

/** The demo film. Nothing is downloaded until the visitor asks to watch it. */
export function Film() {
  const { t } = useI18n();
  const [playing, setPlaying] = useState(false);
  return (
    <figure className="film">
      <div className="film__frame">
        {playing ? (
          <video src={SITE.video.src} poster={SITE.video.poster} controls autoPlay playsInline />
        ) : (
          <button type="button" className="film__poster" onClick={() => setPlaying(true)} aria-label={t.film.play}>
            <img src={SITE.video.poster} alt="" width={1280} height={720} />
            <span className="film__play" aria-hidden>
              <Play size={22} fill="currentColor" />
            </span>
          </button>
        )}
      </div>
      <figcaption>{t.film.caption}</figcaption>
    </figure>
  );
}
