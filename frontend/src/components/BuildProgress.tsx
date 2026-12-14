import { AlertCircle, Check, Loader2 } from "lucide-react";
import { count } from "../lib/format";
import { errorText, useI18n } from "../lib/i18n";
import type { BuildStage, BuildState } from "../lib/types";

type Shown = Exclude<BuildStage, "details">;
const ORDER: Shown[] = ["connect", "catalog", "policies", "index", "starters"];

export function BuildProgress({ build, onCancel }: { build: BuildState; onCancel: () => void }) {
  const { t, lang } = useI18n();
  const failed = build.stage === "error";
  const ready = build.stage === "ready";
  const at = ready ? ORDER.length : failed ? -1 : ORDER.indexOf(build.stage as Shown);

  const detail = (stage: Shown): string | null => {
    if (stage === "catalog" && build.products > 0) return t.build.products(count(build.products, lang));
    if (stage === "policies" && build.policies) return t.build.policiesFound(build.policies.length);
    if (stage === "index" && build.total > 0) {
      return t.build.indexed(count(build.indexed, lang), count(build.total, lang));
    }
    return null;
  };

  if (failed) {
    return (
      <div className="build build--failed" role="alert">
        <AlertCircle size={20} aria-hidden />
        <div>
          <p className="build__title">{t.build.failed}</p>
          <p className="build__error">{errorText(t, build.error?.code, build.error?.message)}</p>
          <button type="button" className="btn btn--ghost" onClick={onCancel}>
            {t.build.tryAnother}
          </button>
        </div>
      </div>
    );
  }

  return (
    <div className="build" role="status" aria-live="polite">
      <div className="build__head">
        <p className="build__title">{ready ? t.build.opening : t.build.title(build.host)}</p>
        {!ready && (
          <button type="button" className="build__cancel" onClick={onCancel}>
            {t.build.cancel}
          </button>
        )}
      </div>
      <ol className="build__steps">
        {ORDER.map((stage, i) => {
          const state = i < at ? "done" : i === at ? "active" : "todo";
          const pct = stage === "index" && build.total > 0 ? Math.round((build.indexed / build.total) * 100) : 0;
          return (
            <li key={stage} className={`bstep bstep--${state}`}>
              <span className="bstep__icon">
                {state === "done" ? <Check size={13} strokeWidth={3} /> : state === "active" ? <Loader2 size={14} className="spin" /> : null}
              </span>
              <span className="bstep__name">{t.build.stages[stage]}</span>
              <span className="bstep__detail">{state !== "todo" ? detail(stage) : null}</span>
              {stage === "index" && state === "active" && (
                <span className="bstep__bar" aria-hidden>
                  <span style={{ width: `${pct}%` }} />
                </span>
              )}
            </li>
          );
        })}
      </ol>
    </div>
  );
}
