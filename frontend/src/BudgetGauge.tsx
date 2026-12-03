import { arcDash, formatUsd } from "./logic";
import type { BudgetView } from "./types";

const RADIUS = 80;
const STATE_TEXT: Record<BudgetView["state"], string> = {
  ok: "Within budget",
  warning: "Approaching budget",
  over: "Over budget",
};

/** Semicircle gauge. Fill is capped at the full arc; the percentage text keeps the true ratio. */
export default function BudgetGauge({ budget }: { budget: BudgetView }) {
  const { length, filled } = arcDash(budget.ratio, RADIUS);
  const percent = Math.round(budget.ratio * 100);
  return (
    <figure className={`budget-gauge tone-${budget.state}`} aria-label={`Budget gauge for ${budget.tenant_id}, ${budget.period}`}>
      <svg viewBox="0 0 200 120" role="img" aria-label={`${percent} percent of budget spent`} className="gauge-svg">
        <path d="M 20 100 A 80 80 0 0 1 180 100" className="gauge-track" pathLength={undefined} />
        <path d="M 20 100 A 80 80 0 0 1 180 100" className="gauge-fill" strokeDasharray={`${filled} ${length}`} />
      </svg>
      <figcaption>
        <strong className="gauge-percent">{percent}%</strong>
        <span className="gauge-state">{STATE_TEXT[budget.state]}</span>
        <small>{formatUsd(budget.spent_usd)} of {formatUsd(budget.budget_usd, 2)} for {budget.period}
          {budget.budget_source === "default" ? " (default budget)" : ""}</small>
      </figcaption>
    </figure>
  );
}
