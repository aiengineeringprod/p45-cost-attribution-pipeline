import { ArrowRight, BookOpen, CheckCircle2, Code2, Layers, ShieldCheck } from "lucide-react";
import { glossary, tools } from "./knowledge-data";

export const CODE_TABS: [string, string][] = [
  ["pipeline", "Orchestration: deadline, claim, one transaction per batch, commit or roll back"],
  ["ingest", "Stage 1: ownership check and idempotent insert per (tenant, event_id)"],
  ["price", "Stage 2: price-version selection, half-open windows and fixture validation"],
  ["attribute", "Stage 3: one attribution row per accepted event, with unassigned fallbacks"],
  ["aggregate", "Stage 4: additive upserts and the budget band"],
  ["store", "Batch claims for Idempotency-Key, budgets, reads and reconciliation"],
  ["contracts", "Versioned request and response schemas with strict fields and bounds"],
  ["api", "HTTP routes, roles, tenant scope and the error envelope"],
];

/** Inline SVG: five stages, with the duplicate path ending at ingest. */
export function PipelineInfographic() {
  const stages = ["Ingest", "Price", "Attribute", "Aggregate"];
  const captions = ["dedupe by event_id", "version in force at event time", "tenant, agent, task, feature", "additive upsert"];
  return (
    <figure className="infographic" aria-label="Pipeline: ingest, price, attribute, aggregate">
      <svg viewBox="0 0 900 170" role="img" aria-labelledby="pipeline-title">
        <title id="pipeline-title">Four-stage cost pipeline</title>
        {stages.map((label, index) => {
          const x = 10 + index * 224;
          return (
            <g key={label} className="infographic-node" style={{ animationDelay: `${index * 0.12}s` }}>
              <rect x={x} y={50} width={190} height={64} rx={12} />
              <text x={x + 95} y={80} textAnchor="middle">{label}</text>
              <text x={x + 95} y={100} textAnchor="middle" className="infographic-caption">{captions[index]}</text>
              {index < stages.length - 1 && <line x1={x + 190} y1={82} x2={x + 224} y2={82} className="infographic-link" />}
            </g>
          );
        })}
        <circle r={6} className="infographic-dot"><animateMotion dur="5s" repeatCount="indefinite" path="M 105 82 L 780 82" /></circle>
        <text x={450} y={150} textAnchor="middle" className="infographic-caption">
          A duplicate stops at ingest. Nothing downstream ever sees it twice.
        </text>
      </svg>
    </figure>
  );
}

/** Inline SVG: one price timeline with the two windows and events on either side of the boundary. */
export function PriceWindowInfographic() {
  return (
    <figure className="infographic" aria-label="Price windows: fixture-2026-01 then fixture-2026-07 at 1 July 2026">
      <svg viewBox="0 0 900 150" role="img" aria-labelledby="window-title">
        <title id="window-title">Two half-open price windows</title>
        <rect x={60} y={44} width={370} height={46} rx={8} className="seg-policy" />
        <text x={245} y={73} textAnchor="middle" className="infographic-caption">fixture-2026-01 (until 1 Jul)</text>
        <rect x={430} y={44} width={410} height={46} rx={8} className="seg-kept" />
        <text x={635} y={73} textAnchor="middle" className="infographic-caption">fixture-2026-07 (open-ended)</text>
        <line x1={430} y1={30} x2={430} y2={104} className="budget-line" />
        <circle cx={380} cy={116} r={6} className="infographic-dot-static" />
        <text x={380} y={140} textAnchor="middle" className="infographic-caption">30 Jun 23:30 UTC: old rates</text>
        <circle cx={470} cy={116} r={6} className="infographic-dot-static" />
        <text x={470} y={140} textAnchor="middle" className="infographic-caption">1 Jul 00:30 UTC: new rates</text>
      </svg>
    </figure>
  );
}

/** Inline SVG: three deliveries of one event collapse into one stored row; a changed copy is refused. */
export function DedupeInfographic() {
  return (
    <figure className="infographic" aria-label="Three identical deliveries collapse into one stored fact">
      <svg viewBox="0 0 900 170" role="img" aria-labelledby="dedupe-title">
        <title id="dedupe-title">Duplicate deliveries collapse at the unique key</title>
        {[0, 1, 2].map((row) => (
          <g key={row}>
            <rect x={30} y={18 + row * 46} width={210} height={34} rx={8} className="seg-policy" />
            <text x={135} y={40 + row * 46} textAnchor="middle" className="infographic-caption">
              {row === 2 ? "event e-1, changed quantity" : `event e-1, delivery ${row + 1}`}
            </text>
            <line x1={240} y1={35 + row * 46} x2={370} y2={80} className="infographic-link" />
          </g>
        ))}
        <rect x={370} y={52} width={200} height={56} rx={10} className="seg-kept" />
        <text x={470} y={84} textAnchor="middle">unique (tenant, event_id)</text>
        <line x1={570} y1={80} x2={650} y2={80} className="infographic-link" />
        <rect x={650} y={44} width={220} height={72} rx={10} className="seg-trunc" />
        <text x={760} y={74} textAnchor="middle">Stored once</text>
        <text x={760} y={96} textAnchor="middle" className="infographic-caption">copies 2 and 3 are duplicate or conflict</text>
      </svg>
    </figure>
  );
}

/** Inline SVG: a commit timeline showing the deadline rollback and the unknown-outcome retry. */
export function FailureInfographic() {
  return (
    <figure className="infographic" aria-label="Failure timeline: deadline rolls back, unknown commit is retried with the same key">
      <svg viewBox="0 0 900 170" role="img" aria-labelledby="failure-title">
        <title id="failure-title">Deadline rollback and unknown-outcome retry</title>
        <line x1={20} y1={90} x2={880} y2={90} className="infographic-link" />
        <rect x={40} y={60} width={230} height={60} rx={10} className="seg-drop" />
        <text x={155} y={86} textAnchor="middle" className="infographic-caption">deadline passes: 504, rolled back</text>
        <rect x={300} y={60} width={230} height={60} rx={10} className="seg-trunc" />
        <text x={415} y={86} textAnchor="middle" className="infographic-caption">commit unconfirmed: 502</text>
        <rect x={560} y={60} width={300} height={60} rx={10} className="seg-kept" />
        <text x={710} y={86} textAnchor="middle" className="infographic-caption">retry, same key: duplicates counted, cost unchanged</text>
        <text x={450} y={150} textAnchor="middle" className="infographic-caption">
          The server never guesses. A 502 means retry with the same key, not start again.
        </text>
      </svg>
    </figure>
  );
}

/** Three views of the same facts must agree. */
export function Architecture() {
  return (
    <div className="architecture" aria-label="Record facts, attribute, aggregate, reconcile">
      {[["01", "Record", "Raw events, one per event ID"], ["02", "Attribute", "One row per accepted event"],
        ["03", "Aggregate", "Additive totals per dimension"], ["04", "Reconcile", "Counts, quantities and cost agree"]].map(
        ([number, title, caption], index) => (
          <div className="arch-pair" key={number}>
            <div className={`arch-node node-${index}`}><span>{number}</span><strong>{title}</strong><small>{caption}</small></div>
            {index < 3 && <ArrowRight className="flow-arrow" size={18} />}
          </div>
        ),
      )}
    </div>
  );
}

export default function Knowledge({ page, module, setModule, source }: {
  page: string; module: string; setModule: (module: string) => void; source: string;
}) {
  return (
    <section className="fade-in">
      <div className="section-heading"><span className="eyebrow">KNOWLEDGE BASE / P45</span>
        <h1>{page}</h1><p>Cost attribution: idempotent usage, versioned prices, and totals that reconcile to the facts.</p></div>
      {page === "About this Project" && (
        <>
          <article className="hero knowledge-hero">
            <div><span className="pill">THEME / FINOPS</span>
              <h2>Every cent traces to a fact.<br />Duplicates are free.</h2>
              <p>Usage events arrive at least once. Each is recorded exactly once, priced with the version in force when it happened, attributed to a tenant, agent, task and feature, and added to additive totals. Those totals reconcile back to the raw events.</p></div>
            <Layers size={100} strokeWidth={1} />
          </article>
          <PipelineInfographic />
          <DedupeInfographic />
          <PriceWindowInfographic />
          <div className="knowledge-grid">
            <article className="card"><BookOpen className="teal" /><h2>Exactly once, per event</h2>
              <p>The unique key on (tenant, event ID) makes a repeat a duplicate. A changed payload under the same ID is a conflict, and the stored fact is never overwritten.</p></article>
            <article className="card"><ShieldCheck className="teal" /><h2>Tenant from the credential</h2>
              <p>A tenant claim in a body is checked, not trusted. A mismatch is refused per event with reason cross_tenant, and cross-tenant platform reads expose aggregates only.</p></article>
            <article className="card"><Layers className="teal" /><h2>Versioned prices</h2>
              <p>Windows are half-open and must not overlap. The version in force at occurred_at prices each event, so a late ingest never changes an earlier period.</p></article>
            <article className="card"><CheckCircle2 className="teal" /><h2>Honest about the numbers</h2>
              <p>The price table is a fixture, not live Azure pricing. Unpriced usage is kept with a reason so the totals still reconcile.</p></article>
          </div>
          <FailureInfographic />
          <Architecture />
        </>
      )}
      {page === "Term Glossary" && (
        <div className="glossary-grid">
          {glossary.map(([term, definition], index) => (
            <article className="card" key={term}><span className="term-number">{String(index + 1).padStart(2, "0")}</span>
              <h2>{term}</h2><p>{definition}</p></article>
          ))}
        </div>
      )}
      {page === "Tools & Frameworks" && (
        <div className="tools-grid">
          {tools.map(([name, description, tag]) => (
            <article className="card tool-card" key={name}><span className="tag">{tag}</span><Layers size={24} className="teal" />
              <h2>{name}</h2><p>{description}</p></article>
          ))}
        </div>
      )}
      {page === "Code Explained" && (
        <>
          <div className="card code-intro"><Code2 className="teal" /><div><h2>Read the code that is actually running</h2>
            <p>These are allowlisted backend source files, read from the API. Configuration and secrets are never exposed.</p></div></div>
          <div className="tabs" role="tablist">
            {CODE_TABS.map(([name]) => (
              <button key={name} className={module === name ? "selected" : ""} onClick={() => setModule(name)}>{name}.py</button>
            ))}
          </div>
          <div className="code-caption">{CODE_TABS.find(([name]) => name === module)?.[1]}</div>
          <pre className="source-code"><code>{source || "Connect to the API to load source."}</code></pre>
        </>
      )}
    </section>
  );
}
