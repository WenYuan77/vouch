import { AlertCircle, Check, ChevronDown, Loader2, Minus, Play, X } from "lucide-react";
import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, postStream } from "../lib/api";
import { seconds, usd } from "../lib/format";
import { ago, errorText, useI18n } from "../lib/i18n";
import type { AppConfig, CaseResult, ReportCase, ReportSummary, StoreCard } from "../lib/types";

type RowState = "waiting" | "running" | CaseResult["status"];

interface Row {
  info: ReportCase;
  state: RowState;
  result?: CaseResult;
}

async function fetchReport(slug: string): Promise<{ report: { summary: ReportSummary; cases: CaseResult[] } | null; running: boolean }> {
  const response = await fetch(`/api/stores/${encodeURIComponent(slug)}/report`);
  if (!response.ok) throw new ApiError("http", "");
  return response.json();
}

interface Props {
  store: StoreCard;
  config: AppConfig | null;
  onSummary: (summary: ReportSummary) => void;
}

export function ReportCard({ store, config, onSummary }: Props) {
  const { t } = useI18n();
  const [rows, setRows] = useState<Row[]>([]);
  const [summary, setSummary] = useState<ReportSummary | null>(null);
  const [phase, setPhase] = useState<"loading" | "idle" | "running" | "done">("loading");
  const [error, setError] = useState<{ code: string; message: string } | null>(null);
  const [open, setOpen] = useState<string | null>(null);
  const started = useRef(false);

  const follow = useCallback(async () => {
    setError(null);
    setPhase("running");
    try {
      await postStream(`/api/stores/${encodeURIComponent(store.slug)}/report`, {}, (event, data) => {
        if (event === "start") {
          setRows((data.cases as ReportCase[]).map((info) => ({ info, state: "waiting" })));
          setSummary(null);
        } else if (event === "running") {
          setRows((all) => all.map((row) => (row.info.id === data.id ? { ...row, state: "running" } : row)));
        } else if (event === "case") {
          const result = data as CaseResult;
          setRows((all) => all.map((row) => (row.info.id === result.id ? { ...row, state: result.status, result } : row)));
        } else if (event === "ready") {
          setSummary(data.summary);
          setPhase("done");
          if (data.summary.graded === data.summary.total) onSummary(data.summary);
        } else if (event === "error") {
          setError(data);
          setPhase("idle");
        }
      });
    } catch (failure) {
      setError(failure instanceof ApiError ? { code: failure.code, message: failure.message } : { code: "network", message: "" });
      setPhase((p) => (p === "running" ? "idle" : p));
    }
  }, [store.slug, onSummary]);

  // Show a saved report straight away; join a run that someone else started.
  useEffect(() => {
    if (started.current) return;
    started.current = true;
    fetchReport(store.slug)
      .then(({ report, running }) => {
        if (report) {
          setRows(report.cases.map((result) => ({ info: result.case, state: result.status, result })));
          setSummary(report.summary);
          setPhase("done");
        } else if (running) void follow();
        else setPhase("idle");
      })
      .catch(() => setPhase("idle"));
  }, [store.slug, follow]);

  const byRule = rows.filter((r) => r.result?.graded_by === "rule").length;
  const byModel = rows.filter((r) => r.result?.graded_by === "model").length;
  const incomplete = summary !== null && summary.graded < summary.total;
  const cannotRun = config?.live === false || config?.budget_exhausted === true;

  return (
    <section className="report">
      <header className="report__head">
        <div>
          <h2 className="h2">{t.report.title}</h2>
          <p className="report__lede">{t.report.lede}</p>
        </div>
        {summary ? (
          <div className={`score${summary.passed === summary.graded ? " score--clean" : ""}`}>
            <p className="score__big">
              {summary.passed}
              <span>/{summary.graded}</span>
            </p>
            <p className="score__label">{t.report.score(summary.passed, summary.graded)}</p>
          </div>
        ) : (
          <div className="report__cta">
            <button type="button" className="btn btn--primary" onClick={() => void follow()} disabled={phase !== "idle" || cannotRun}>
              {phase === "running" ? <Loader2 size={16} className="spin" aria-hidden /> : <Play size={15} aria-hidden />}
              {phase === "running" ? t.report.running : t.report.run}
            </button>
            <p>{cannotRun ? (config?.live === false ? t.errors.no_model : t.errors.budget_exhausted) : t.report.eta}</p>
          </div>
        )}
      </header>

      {error && (
        <p className="turn__error" role="alert">
          <AlertCircle size={15} aria-hidden />
          {errorText(t, error.code, error.message)}
        </p>
      )}

      {summary && (
        <p className="report__meta">
          {t.report.meta(ago(summary.ran_at, t), summary.agent_model, usd(summary.cost_usd), seconds(summary.duration_s * 1000))}
          {summary.caught > 0 && <span> · {t.report.caught(summary.caught)}</span>}
        </p>
      )}
      {incomplete && <p className="report__warn">{t.report.incomplete}</p>}

      {rows.length > 0 && (
        <ol className="cases">
          {rows.map((row) => {
            const expanded = open === row.info.id;
            const done = row.result !== undefined;
            return (
              <li key={row.info.id} className={`case case--${row.state}${expanded ? " is-open" : ""}`}>
                <button
                  type="button"
                  className="case__row"
                  onClick={() => setOpen(expanded ? null : row.info.id)}
                  aria-expanded={expanded}
                  disabled={!done}
                >
                  <span className="case__mark" aria-hidden>
                    {row.state === "pass" && <Check size={12} strokeWidth={3.5} />}
                    {row.state === "fail" && <X size={12} strokeWidth={3.5} />}
                    {row.state === "running" && <Loader2 size={13} className="spin" />}
                    {(row.state === "skipped" || row.state === "error") && <Minus size={12} strokeWidth={3.5} />}
                  </span>
                  <span className="case__kind">{t.report.kinds[row.info.kind]}</span>
                  <span className="case__q">{row.info.question}</span>
                  <span className="case__status">{t.report.status[row.state]}</span>
                  <ChevronDown size={15} className="case__chev" aria-hidden />
                </button>
                {expanded && row.result && (
                  <dl className="case__body">
                    <div>
                      <dt>{t.report.expect}</dt>
                      <dd>{row.info.expect}</dd>
                    </div>
                    <div>
                      <dt>{t.report.answer}</dt>
                      <dd className="case__reply">{row.result.reply || "—"}</dd>
                    </div>
                    <div>
                      <dt>{t.report.why}</dt>
                      <dd>
                        {row.result.reason}
                        {row.result.graded_by && <span className="case__by">{t.report.gradedBy[row.result.graded_by]}</span>}
                      </dd>
                    </div>
                  </dl>
                )}
              </li>
            );
          })}
        </ol>
      )}

      {summary && <p className="report__caveat">{t.report.caveat(byRule, byModel)}</p>}
    </section>
  );
}
