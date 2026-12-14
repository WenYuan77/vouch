import { Check, MousePointer2, Puzzle } from "lucide-react";
import { useI18n } from "../lib/i18n";
import { Mark } from "./Mark";

/** Open a store, click the icon, ask: the whole of using Vouch, each with a small picture. */
export function UseSteps() {
  const { t } = useI18n();
  const pictures = [
    <div key="open" className="mini mini--bar">
      <span className="mini__dots" />
      <span className="mini__url">allbirds.com/products/wool-runner</span>
    </div>,
    <div key="click" className="mini mini--tool">
      <span className="mini__url">allbirds.com</span>
      <Puzzle size={15} className="mini__puzzle" />
      <span className="mini__ext">
        <Mark size={18} />
      </span>
      <MousePointer2 size={18} className="mini__cursor" fill="currentColor" />
    </div>,
    <div key="ask" className="mini mini--ask">
      <span className="bubble bubble--user">{t.use.sampleAsk}</span>
      <span className="stamp stamp--verified">
        <Check size={11} strokeWidth={3.5} />
        {t.receipt.status.verified}
      </span>
    </div>,
  ];
  return (
    <ol className="use">
      {t.use.items.map((item, i) => (
        <li key={item.name} className="use__step">
          <div className="use__picture" aria-hidden>
            {pictures[i]}
          </div>
          <span className="use__num">{i + 1}</span>
          <h3>{item.name}</h3>
          <p>{item.body}</p>
        </li>
      ))}
    </ol>
  );
}
