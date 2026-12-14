import { Maximize, Minimize, Pause, Play, Volume2, VolumeX } from "lucide-react";
import { useEffect, useRef, useState } from "react";
import { useI18n } from "../lib/i18n";
import { SITE } from "../site";

function clock(seconds: number): string {
  const whole = Math.max(0, Math.floor(seconds));
  return `${Math.floor(whole / 60)}:${String(whole % 60).padStart(2, "0")}`;
}

/**
 * The demo film, in the visitor's language. Nothing is downloaded until they
 * ask to watch it.
 *
 * The controls are our own and sit under the picture, not over it: the film's
 * captions run along its bottom edge, exactly where a browser draws its controls.
 */
export function Film() {
  const { t, lang } = useI18n();
  const film = SITE.video[lang];
  const [started, setStarted] = useState(false);
  const [playing, setPlaying] = useState(false);
  const [muted, setMuted] = useState(false);
  const [full, setFull] = useState(false);
  const [time, setTime] = useState(0);
  const [length, setLength] = useState(0);
  const video = useRef<HTMLVideoElement>(null);
  const shell = useRef<HTMLDivElement>(null);

  // Another language is another film: go back to its poster.
  useEffect(() => {
    setStarted(false);
    setPlaying(false);
    setTime(0);
    setLength(0);
  }, [lang]);

  useEffect(() => {
    const changed = () => setFull(document.fullscreenElement === shell.current);
    document.addEventListener("fullscreenchange", changed);
    return () => document.removeEventListener("fullscreenchange", changed);
  }, []);

  const toggle = () => {
    const el = video.current;
    if (!el) return;
    if (el.paused) void el.play();
    else el.pause();
  };

  const seek = (to: number) => {
    if (video.current) video.current.currentTime = to;
    setTime(to);
  };

  const fullScreen = () => {
    if (document.fullscreenElement) {
      void document.exitFullscreen();
    } else if (shell.current?.requestFullscreen) {
      void shell.current.requestFullscreen();
    } else {
      // iPhones only let the video itself go full screen, with their own controls.
      (video.current as (HTMLVideoElement & { webkitEnterFullscreen?: () => void }) | null)?.webkitEnterFullscreen?.();
    }
  };

  const played = length > 0 ? (time / length) * 100 : 0;

  return (
    <figure className="film">
      <div className={`film__shell${started ? " film__shell--on" : ""}`} ref={shell}>
        <div className="film__frame">
          {started ? (
            <video
              key={film.src}
              ref={video}
              src={film.src}
              poster={film.poster}
              autoPlay
              playsInline
              muted={muted}
              onClick={toggle}
              onPlay={() => setPlaying(true)}
              onPause={() => setPlaying(false)}
              onEnded={() => setPlaying(false)}
              onTimeUpdate={(e) => setTime(e.currentTarget.currentTime)}
              onLoadedMetadata={(e) => setLength(e.currentTarget.duration)}
            />
          ) : (
            <button type="button" className="film__poster" onClick={() => setStarted(true)} aria-label={t.film.play}>
              <img src={film.poster} alt="" width={1280} height={720} />
              <span className="film__play" aria-hidden>
                <Play size={22} fill="currentColor" />
              </span>
            </button>
          )}
        </div>
        {started && (
          <div className="film__bar">
            <button type="button" className="film__btn" onClick={toggle} aria-label={playing ? t.film.pause : t.film.play}>
              {playing ? <Pause size={16} fill="currentColor" /> : <Play size={16} fill="currentColor" />}
            </button>
            <input
              className="film__seek"
              type="range"
              min={0}
              max={length || 1}
              step={0.1}
              value={time}
              onChange={(e) => seek(Number(e.currentTarget.value))}
              aria-label={t.film.seek}
              style={{ "--played": `${played}%` } as React.CSSProperties}
            />
            <span className="film__time">
              {clock(time)} / {clock(length)}
            </span>
            <button type="button" className="film__btn" onClick={() => setMuted(!muted)} aria-label={muted ? t.film.unmute : t.film.mute}>
              {muted ? <VolumeX size={17} /> : <Volume2 size={17} />}
            </button>
            <button type="button" className="film__btn" onClick={fullScreen} aria-label={full ? t.film.exitFull : t.film.full}>
              {full ? <Minimize size={16} /> : <Maximize size={16} />}
            </button>
          </div>
        )}
      </div>
      <figcaption>{t.film.caption}</figcaption>
    </figure>
  );
}
