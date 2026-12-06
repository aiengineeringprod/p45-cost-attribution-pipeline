import { useCallback, useEffect, useState } from "react";
import type { FormEvent } from "react";
import {
  Braces, BookOpen, ChevronRight, CircleHelp, Code2, Database, ExternalLink, FileText, Layers, Library, LogOut,
  Play, RotateCcw, Send, ShieldCheck, Sparkles, X,
} from "lucide-react";
import type { LucideIcon } from "lucide-react";
import BudgetGauge from "./BudgetGauge";
import CostFlow from "./CostFlow";
import Knowledge from "./Knowledge";
import Quiz from "./Quiz";
import BookLink from "./BookLink";
import {
  METER_LABEL, METERS, TOKEN_METERS, currentPeriod, formatCount, formatUsd, isValidPeriod, outcomeHeadline,
  percentOf, reasonLabel, validateEventDraft,
} from "./logic";
import type {
  ApiOperation, AttributionBy, BatchView, BreakdownRow, BudgetView, EventView, Meter, PriceTable, Reconciliation,
  ScenarioSummary, Session, TenantTotal,
} from "./types";

const WORKSPACE = ["Cost Flow", "Attribution", "Tenant Totals", "Events", "Price Table"];
const KNOWLEDGE_PAGES = ["About this Project", "From the Book", "Code Explained", "Tools & Frameworks", "Term Glossary", "API Explorer"];
const QUIZ_PAGE = "Check My Understanding";
const GROUPS: AttributionBy[] = ["agent", "task", "feature", "meter", "price_version", "model"];

const message = (failure: unknown, fallback: string) => (failure instanceof Error ? failure.message : fallback);
const newKey = () => (crypto.randomUUID ? crypto.randomUUID() : `key-${Date.now()}-${Math.random().toString(16).slice(2)}`);

function StatusPill({ status }: { status: string }) {
  return <span className={`status status-${status}`}><span />{status.replaceAll("_", " ")}</span>;
}

function StateBadge({ state }: { state: BudgetView["state"] }) {
  const label = state === "ok" ? "within budget" : state;
  return <span className={`status budget-${state}`}><span />{label}</span>;
}

export default function App() {
  const [page, setPage] = useState("Cost Flow");
  const [key, setKey] = useState("");
  const [keyDraft, setKeyDraft] = useState("");
  const [session, setSession] = useState<Session | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [scenarios, setScenarios] = useState<ScenarioSummary[]>([]);
  const [lastBatch, setLastBatch] = useState<BatchView | null>(null);
  const [batches, setBatches] = useState<BatchView[]>([]);
  const [budget, setBudget] = useState<BudgetView | null>(null);
  const [totals, setTotals] = useState<TenantTotal[]>([]);
  const [reconciliation, setReconciliation] = useState<Reconciliation | null>(null);
  const [events, setEvents] = useState<EventView[]>([]);
  const [prices, setPrices] = useState<PriceTable | null>(null);
  const [period, setPeriod] = useState(currentPeriod());
  const [by, setBy] = useState<AttributionBy>("agent");
  const [breakdown, setBreakdown] = useState<BreakdownRow[]>([]);
  const [draft, setDraft] = useState({ agent: "planner", task: "t-101", feature: "chat", meter: "input_tokens" as Meter,
    model: "fixture-large", quantity: 1000 });
  const [lastManual, setLastManual] = useState<{ body: unknown; key: string } | null>(null);
  const [budgetDraft, setBudgetDraft] = useState({ tenant: "learning-lab", amount: "0.50" });
  const [module, setModule] = useState("pipeline");
  const [source, setSource] = useState("");
  const [operations, setOperations] = useState<ApiOperation[]>([]);
  const [swagger, setSwagger] = useState(false);

  const api = useCallback(async <T,>(path: string, init?: RequestInit): Promise<T> => {
    const response = await fetch(path, {
      ...init,
      headers: { ...(init?.body ? { "Content-Type": "application/json" } : {}), "X-API-Key": key, ...init?.headers },
    });
    const data = response.status === 204 ? null : await response.json();
    if (!response.ok) throw new Error(`${data?.error?.code || response.status}: ${data?.error?.message || "Request failed"}`);
    return data as T;
  }, [key]);

  const refreshAll = useCallback(async () => {
    if (!session) return;
    const safe = async <T,>(work: () => Promise<T>, apply: (value: T) => void) => {
      try { apply(await work()); } catch (failure) { setError(message(failure, "Refresh failed")); }
    };
    await Promise.all([
      safe(() => api<BudgetView>(`/api/v1/budgets/${session.tenant_id}`), setBudget),
      safe(() => api<Reconciliation>("/api/v1/reconciliation"), setReconciliation),
      safe(() => api<BatchView[]>("/api/v1/usage/batches"), setBatches),
      safe(() => api<EventView[]>("/api/v1/events?limit=25"), setEvents),
      safe(() => api<TenantTotal[]>("/api/v1/tenants/totals"), setTotals),
    ]);
  }, [api, session]);

  useEffect(() => {
    if (!session) return;
    void refreshAll();
    api<ScenarioSummary[]>("/api/v1/scenarios").then(setScenarios).catch(() => setScenarios([]));
    api<PriceTable>("/api/v1/prices").then(setPrices).catch(() => setPrices(null));
  }, [api, session, refreshAll]);

  useEffect(() => {
    if (!session || page !== "Attribution") return;
    let disposed = false;
    api<BreakdownRow[]>(`/api/v1/attributions?period=${period}&by=${by}`)
      .then((rows) => { if (!disposed) setBreakdown(rows); })
      .catch((failure: unknown) => { if (!disposed) setError(message(failure, "Breakdown failed")); });
    api<Reconciliation>(`/api/v1/reconciliation?period=${period}`).then((value) => { if (!disposed) setReconciliation(value); })
      .catch(() => undefined);
    return () => { disposed = true; };
  }, [api, by, page, period, session]);

  useEffect(() => {
    if (page !== "Code Explained" || !session) return;
    let disposed = false;
    setSource("");
    api<{ source: string }>(`/api/v1/code/${module}`).then((result) => { if (!disposed) setSource(result.source); })
      .catch((failure: unknown) => { if (!disposed) setError(message(failure, "Source loading failed")); });
    return () => { disposed = true; };
  }, [api, module, page, session]);

  useEffect(() => {
    if (page !== "API Explorer") return;
    let disposed = false;
    fetch("/openapi.json").then((response) => response.json()).then((schema: { paths: Record<string, Record<string, { summary?: string }>> }) => {
      if (!disposed) setOperations(Object.entries(schema.paths).flatMap(([path, methods]) =>
        Object.entries(methods).filter(([method]) => ["get", "post", "put", "delete"].includes(method))
          .map(([method, operation]) => ({ path, method, summary: operation.summary || path }))));
    }).catch((failure: unknown) => { if (!disposed) setError(message(failure, "OpenAPI loading failed")); });
    return () => { disposed = true; };
  }, [page]);

  const connect = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      const nextKey = keyDraft.trim();
      const response = await fetch("/api/v1/session", { headers: { "X-API-Key": nextKey } });
      const data = await response.json();
      if (!response.ok) throw new Error(`${data?.error?.code || response.status}: ${data?.error?.message || "Connection failed"}`);
      setKey(nextKey); setKeyDraft(""); setSession(data as Session);
    } catch (failure) { setError(message(failure, "Connection failed")); }
    finally { setBusy(false); }
  };

  const disconnect = () => {
    setKey(""); setSession(null); setLastBatch(null); setBatches([]); setBudget(null); setTotals([]);
    setEvents([]); setReconciliation(null); setLastManual(null);
  };

  const runScenario = async (name: string) => {
    setBusy(true); setError("");
    try {
      const result = await api<BatchView>(`/api/v1/scenarios/${name}/run`, { method: "POST" });
      setLastBatch(result);
      await refreshAll();
    } catch (failure) { setError(message(failure, "Scenario failed")); }
    finally { setBusy(false); }
  };

  const sendManual = async (event: FormEvent) => {
    event.preventDefault();
    if (!session) return;
    const problem = validateEventDraft({ ...draft, task: draft.task, feature: draft.feature, model: TOKEN_METERS.includes(draft.meter) ? draft.model : "" });
    if (problem) { setError(problem); return; }
    const idempotencyKey = newKey();
    const body = {
      events: [{
        event_id: `ui-${Date.now()}`, agent_id: draft.agent, task_id: draft.task || undefined,
        feature: draft.feature || undefined, meter: draft.meter,
        model: TOKEN_METERS.includes(draft.meter) ? draft.model : undefined,
        quantity: String(draft.quantity), occurred_at: new Date().toISOString(),
      }],
    };
    setLastManual({ body, key: idempotencyKey });
    await postBatch(body, idempotencyKey);
  };

  const postBatch = async (body: unknown, idempotencyKey: string) => {
    setBusy(true); setError("");
    try {
      const result = await api<BatchView>("/api/v1/usage/batches", {
        method: "POST", body: JSON.stringify(body), headers: { "Idempotency-Key": idempotencyKey },
      });
      setLastBatch(result);
      await refreshAll();
    } catch (failure) { setError(message(failure, "Batch failed")); }
    finally { setBusy(false); }
  };

  const resendManual = () => { if (lastManual) void postBatch(lastManual.body, lastManual.key); };

  const saveBudget = async (event: FormEvent) => {
    event.preventDefault();
    setBusy(true); setError("");
    try {
      await api<BudgetView>(`/api/v1/budgets/${budgetDraft.tenant}?period=${period}`, {
        method: "PUT", body: JSON.stringify({ budget_usd: budgetDraft.amount }),
      });
      await refreshAll();
    } catch (failure) { setError(message(failure, "Budget save failed")); }
    finally { setBusy(false); }
  };

  const isFinops = session?.role === "finops";
  const isProducer = session?.role === "producer";
  const nav = (label: string, Icon: LucideIcon, sub = false) => (
    <button key={label} className={`nav-item ${page === label ? "active" : ""} ${sub ? "sub" : ""}`}
      aria-current={page === label ? "page" : undefined} onClick={() => setPage(label)}>
      <Icon size={17} /><span>{label}</span>{page === label && <span className="nav-indicator" />}
    </button>
  );
  const workspaceIcons: LucideIcon[] = [Sparkles, Layers, Database, FileText, Braces];
  const knowledgeIcons: Record<string, LucideIcon> = {
    "About this Project": FileText, "From the Book": BookOpen, "Code Explained": Code2,
    "Tools & Frameworks": Layers, "Term Glossary": BookOpen, "API Explorer": Braces,
  };
  const maxTenantCost = Math.max(0.000001, ...totals.map((row) => Number(row.cost_usd)));
  const maxBreakdown = Math.max(0.000001, ...breakdown.map((row) => Number(row.cost_usd)));

  return (
    <div className="app-shell">
      <aside className="sidebar">
        <div className="brand"><div className="brand-icon"><Library size={23} /></div><div>AGENT<span>ENGINEERING LABS</span></div></div>
        <div className="project-switch"><span className="project-icon">45</span><div>Cost Attribution<small>Volume 05 / Project 45</small></div><ChevronRight size={15} /></div>
        <nav aria-label="Main navigation">
          <span className="nav-label">WORKSPACE</span>
          {WORKSPACE.map((label, index) => nav(label, workspaceIcons[index]))}
          <span className="nav-label knowledge-label"><BookOpen size={13} /> KNOWLEDGE BASE</span>
          {KNOWLEDGE_PAGES.map((label) => nav(label, knowledgeIcons[label] ?? BookOpen, true))}
        </nav>
        <div className="sidebar-bottom">
          {nav(QUIZ_PAGE, CircleHelp)}
          <div className="environment"><span className={`connection-dot ${session ? "online" : ""}`} />
            <div>{session ? "Connected workspace" : "Workspace disconnected"}<small>{session ? `${session.tenant_id} / ${session.role}` : "Connect with your API key"}</small></div>
            {session && <button className="icon-button" aria-label="Disconnect" onClick={disconnect}><LogOut size={15} /></button>}</div>
        </div>
      </aside>
      <div className="main-shell">
        <header className="topbar"><div>Projects <ChevronRight size={13} /> <span>P45</span><ChevronRight size={13} /><strong>{page}</strong></div>
          <span className="top-label"><ShieldCheck size={14} /> Prices are fixtures, not live Azure</span></header>
        <main>
          {error && <div className="error-banner" role="alert">{error}<button aria-label="Dismiss error" onClick={() => setError("")}><X size={16} /></button></div>}
          {!session && (
            <form className="connection-card card" onSubmit={(event) => { void connect(event); }}>
              <div><strong>Connect to your cost workspace</strong><p>Use a key from your local .env. The key stays in memory and is cleared on refresh.</p></div>
              <label className="sr-only" htmlFor="api-key">API key</label>
              <input id="api-key" type="password" autoComplete="off" placeholder="Enter your API key" value={keyDraft} onChange={(event) => setKeyDraft(event.target.value)} required />
              <button className="primary" disabled={busy}>{busy ? "Connecting..." : "Connect"}</button>
            </form>
          )}

          {page === "Cost Flow" && (
            <section className="fade-in">
              <div className="page-title"><div><span className="eyebrow">PROJECT 45 / COST ATTRIBUTION</span><h1>From raw usage to attributed cost</h1>
                <p>Run a fixture scenario or send one usage event. Watch each stage count what it kept, what it refused, and what it added.</p></div>
                <span className="chapter-tag"><Layers size={14} /> {session?.price_version ?? "price version"}</span></div>
              <CostFlow batch={lastBatch} busy={busy} />
              <div className="stat-grid">
                <div className="card budget-card"><h2>Budget for {session?.tenant_id ?? "your tenant"}</h2>
                  {budget ? <BudgetGauge budget={budget} /> : <p className="muted">Connect to load the gauge.</p>}</div>
                <div className="stat-card"><span>RECONCILED<ShieldCheck size={15} /></span>
                  <strong>{reconciliation ? (reconciliation.balanced ? "Yes" : "No") : "-"}</strong>
                  <small>{reconciliation ? `${formatCount(reconciliation.raw_events)} raw events, ${formatCount(reconciliation.attributed_events)} attributed` : "Raw vs attributed vs aggregate"}</small></div>
                <div className="stat-card"><span>LAST BATCH<Sparkles size={15} /></span>
                  <strong>{lastBatch ? formatUsd(lastBatch.cost_usd) : "-"}</strong>
                  <small>{lastBatch ? outcomeHeadline(lastBatch) : "No batch sent yet"}</small></div>
                <div className="stat-card"><span>DUPLICATES<FileText size={15} /></span>
                  <strong>{lastBatch ? formatCount(lastBatch.duplicates) : "-"}</strong>
                  <small>Repeats recorded once. They add no cost.</small></div>
              </div>
              <div className="lab-grid">
                <div>
                  <h2>Replayable scenarios</h2>
                  <div className="scenario-grid">
                    {scenarios.map((scenario) => (
                      <article className="card scenario" key={scenario.name}>
                        <span className="status status-completed"><span />{formatUsd(scenario.expected_cost_usd)}</span>
                        <h3>{scenario.title}</h3><p>{scenario.description}</p>
                        <small>{scenario.expected_events} events, {scenario.expected_duplicates} duplicates, {scenario.expected_rejected} rejected</small>
                        <button className="secondary small" disabled={!session || busy || !isProducer} onClick={() => { void runScenario(scenario.name); }}>
                          <Play size={13} /> Run scenario</button>
                      </article>
                    ))}
                    {scenarios.length === 0 && <p className="muted">Connect to load the fixture scenarios.</p>}
                    {session && !isProducer && <p className="muted">Your role is read-only. Only producers can send usage.</p>}
                  </div>
                </div>
                <form className="card compose" onSubmit={(event) => { void sendManual(event); }}>
                  <h2>Send one usage event</h2>
                  <div className="form-row">
                    <label>Agent<input aria-label="Agent" value={draft.agent} onChange={(event) => setDraft({ ...draft, agent: event.target.value })} /></label>
                    <label>Task<input aria-label="Task" value={draft.task} onChange={(event) => setDraft({ ...draft, task: event.target.value })} /></label>
                  </div>
                  <div className="form-row">
                    <label>Feature<input aria-label="Feature" value={draft.feature} onChange={(event) => setDraft({ ...draft, feature: event.target.value })} /></label>
                    <label>Quantity<input aria-label="Quantity" type="number" min={0} step="0.001" value={draft.quantity} onChange={(event) => setDraft({ ...draft, quantity: Number(event.target.value) })} /></label>
                  </div>
                  <div className="form-row">
                    <label>Meter<select aria-label="Meter" value={draft.meter} onChange={(event) => setDraft({ ...draft, meter: event.target.value as Meter })}>
                      {METERS.map((meter) => <option key={meter} value={meter}>{METER_LABEL[meter]}</option>)}</select></label>
                    <label>Model<select aria-label="Model" value={draft.model} disabled={!TOKEN_METERS.includes(draft.meter)} onChange={(event) => setDraft({ ...draft, model: event.target.value })}>
                      <option value="fixture-large">fixture-large</option><option value="fixture-small">fixture-small</option></select></label>
                  </div>
                  <div className="form-actions">
                    <button className="primary" disabled={!isProducer || busy}><Send size={14} /> {busy ? "Sending..." : "Send event"}</button>
                    <button type="button" className="secondary" disabled={!lastManual || busy} onClick={resendManual}><RotateCcw size={14} /> Resend with same key</button>
                  </div>
                </form>
              </div>
              {lastBatch && (
                <section className="result card" aria-label="Batch result">
                  <div className="card-heading"><div><span className="eyebrow">BATCH {lastBatch.id.slice(0, 8)} / {lastBatch.outcome.toUpperCase()}</span>
                    <h2>{outcomeHeadline(lastBatch)}</h2></div><StatusPill status={lastBatch.status} /></div>
                  <div className="mini-metrics">
                    <div><strong>{lastBatch.accepted}</strong><span>accepted</span></div>
                    <div><strong>{lastBatch.duplicates}</strong><span>duplicates</span></div>
                    <div><strong>{lastBatch.conflicts + lastBatch.rejected}</strong><span>refused</span></div>
                  </div>
                  {lastBatch.rejections.length > 0 && <ul className="evidence-list">{lastBatch.rejections.map((item) =>
                    <li key={item.event_id}><strong>{item.event_id}</strong><code>{reasonLabel(item.reason)}</code></li>)}</ul>}
                  <p className="muted">Price versions used: {lastBatch.price_versions.join(", ") || "none"} / request {lastBatch.request_id}</p>
                </section>
              )}
            </section>
          )}

          {page === "Attribution" && (
            <section className="fade-in">
              <div className="page-title"><div><span className="eyebrow">ATTRIBUTION / {session?.tenant_id ?? "tenant"}</span><h1>Cost by who, what and why</h1>
                <p>Every accepted event lands in one attribution row. These totals are sums of the aggregates, checked against the raw events.</p></div></div>
              <div className="form-row toolbar">
                <label>Period (UTC)<input aria-label="Period" value={period} onChange={(event) => setPeriod(event.target.value)} />
                  {!isValidPeriod(period) && <small className="muted">Use YYYY-MM.</small>}</label>
                <label>Group by<select aria-label="Group by" value={by} onChange={(event) => setBy(event.target.value as AttributionBy)}>
                  {GROUPS.map((group) => <option key={group} value={group}>{group.replace("_", " ")}</option>)}</select></label>
              </div>
              <div className="lab-grid">
                <div className="card">
                  <table aria-label="Cost breakdown">
                    <thead><tr><th>{by.replace("_", " ")}</th><th>Events</th><th>Quantity</th><th>Cost</th></tr></thead>
                    <tbody>{breakdown.map((row) => (
                      <tr key={row.key}><td><strong>{row.key}</strong>
                        <span className="mini-bar"><span style={{ width: `${percentOf(Number(row.cost_usd), maxBreakdown)}%` }} /></span></td>
                        <td>{formatCount(row.event_count)}</td><td>{row.quantity}</td><td>{formatUsd(row.cost_usd)}</td></tr>))}</tbody>
                  </table>
                  {breakdown.length === 0 && <p className="muted">No attributed cost in this period yet.</p>}
                </div>
                <div className="card reconcile-card">
                  <h2>Reconciliation</h2>
                  {reconciliation && <>
                    <span className={`status ${reconciliation.balanced ? "status-completed" : "status-failed"}`}><span />{reconciliation.balanced ? "balanced" : "not balanced"}</span>
                    <ul className="evidence-list">
                      <li><strong>Raw events</strong><code>{formatCount(reconciliation.raw_events)}</code></li>
                      <li><strong>Attribution rows</strong><code>{formatCount(reconciliation.attributed_events)}</code></li>
                      <li><strong>Aggregate events</strong><code>{formatCount(reconciliation.aggregate_events)}</code></li>
                      <li><strong>Attributed cost</strong><code>{formatUsd(reconciliation.attributed_cost_usd)}</code></li>
                      <li><strong>Aggregate cost</strong><code>{formatUsd(reconciliation.aggregate_cost_usd)}</code></li>
                    </ul></>}
                </div>
              </div>
            </section>
          )}

          {page === "Tenant Totals" && (
            <section className="fade-in">
              <div className="page-title"><div><span className="eyebrow">TENANT TOTALS / {period}</span><h1>Spend against each tenant's budget</h1>
                <p>{isFinops ? "Platform view: totals for every tenant, as aggregates only." : "You see your own tenant. Cross-tenant totals need the finops role."}</p></div></div>
              <div className="lab-grid">
                <div className="card">
                  <table aria-label="Tenant totals">
                    <thead><tr><th>Tenant</th><th>Events</th><th>Spend</th><th>Budget</th><th>Gauge</th></tr></thead>
                    <tbody>{totals.map((row) => (
                      <tr key={row.tenant_id}><td><strong>{row.tenant_id}</strong></td><td>{formatCount(row.event_count)}</td>
                        <td>{formatUsd(row.cost_usd)}</td><td>{formatUsd(row.budget_usd, 2)}</td>
                        <td><span className="mini-bar"><span className={`bar-${row.state}`} style={{ width: `${percentOf(Number(row.cost_usd), maxTenantCost)}%` }} /></span>
                          <StateBadge state={row.state} /></td></tr>))}</tbody>
                  </table>
                  {totals.length === 0 && <p className="muted">No tenant has usage in this period.</p>}
                </div>
                <div className="card">
                  {budget && <BudgetGauge budget={budget} />}
                  {isFinops ? (
                    <form className="ingest-form" onSubmit={(event) => { void saveBudget(event); }}>
                      <h2>Set a monthly budget</h2>
                      <label>Tenant<input aria-label="Budget tenant" value={budgetDraft.tenant} onChange={(event) => setBudgetDraft({ ...budgetDraft, tenant: event.target.value })} /></label>
                      <label>Budget (USD)<input aria-label="Budget amount" value={budgetDraft.amount} onChange={(event) => setBudgetDraft({ ...budgetDraft, amount: event.target.value })} /></label>
                      <button className="primary" disabled={busy}>Save budget</button>
                    </form>
                  ) : <p className="muted">Budgets are set by the finops role. The gauge is advisory: usage is always recorded.</p>}
                </div>
              </div>
            </section>
          )}

          {page === "Events" && (
            <section className="fade-in">
              <div className="page-title"><div><span className="eyebrow">LEDGER / {session?.tenant_id ?? "tenant"}</span><h1>Recent events and their price</h1>
                <p>Each row is one stored usage fact with the version that priced it. Metadata only: no prompt or completion text is stored.</p></div></div>
              <div className="card">
                <table aria-label="Recent events">
                  <thead><tr><th>Event</th><th>Agent</th><th>Task</th><th>Meter</th><th>Quantity</th><th>Status</th><th>Price version</th><th>Cost</th></tr></thead>
                  <tbody>{events.map((row) => (
                    <tr key={row.event_id}><td><code>{row.event_id}</code><small>{reasonLabel(row.reason)}</small></td>
                      <td>{row.agent_id}</td><td>{row.task_id}</td><td>{METER_LABEL[row.meter]}</td><td>{row.quantity}</td>
                      <td><StatusPill status={row.status} /></td><td>{row.price_version}</td><td>{formatUsd(row.cost_usd)}</td></tr>))}</tbody>
                </table>
                {events.length === 0 && <p className="muted">No events yet. Run a scenario from Cost Flow.</p>}
              </div>
              <div className="card batch-history">
                <h2>Recent batches</h2>
                <table aria-label="Recent batches">
                  <thead><tr><th>Batch</th><th>Received</th><th>New</th><th>Duplicates</th><th>Refused</th><th>Cost added</th></tr></thead>
                  <tbody>{batches.map((row) => (
                    <tr key={row.id}><td><code>{row.id.slice(0, 8)}</code><small>{row.idempotency_key ? "keyed" : "no key"}</small></td>
                      <td>{row.received}</td><td>{row.accepted}</td><td>{row.duplicates}</td>
                      <td>{row.conflicts + row.rejected}</td><td>{formatUsd(row.cost_usd)}</td></tr>))}</tbody>
                </table>
                {batches.length === 0 && <p className="muted">No batches yet.</p>}
              </div>
            </section>
          )}

          {page === "Price Table" && (
            <section className="fade-in">
              <div className="page-title"><div><span className="eyebrow">PRICE TABLE / FIXTURE</span><h1>Versioned prices in force</h1></div></div>
              <div className="notice"><strong>Fixture prices for offline learning.</strong> These numbers are illustrative. They are not live Azure OpenAI or Azure Monitor prices, and no Azure calls are made.</div>
              <div className="scenario-grid">
                {prices?.versions.map((version) => (
                  <article className="card" key={version.version}>
                    <div className="card-heading"><h2>{version.version}</h2>
                      <span className={`status ${version.in_force_now ? "status-completed" : ""}`}><span />{version.in_force_now ? "in force now" : "historical"}</span></div>
                    <p className="muted">From {version.effective_from} to {version.effective_to ?? "open-ended"} (start inclusive, end exclusive)</p>
                    <table><thead><tr><th>Meter</th><th>Model</th><th>Per unit</th><th>Price (USD)</th></tr></thead>
                      <tbody>{version.rates.map((rate) => (
                        <tr key={`${rate.meter}-${rate.model}`}><td>{METER_LABEL[rate.meter]}</td><td>{rate.model}</td>
                          <td>{rate.unit_size === 1 ? "1 unit" : `${formatCount(rate.unit_size)} units`}</td><td>{rate.unit_price_usd}</td></tr>))}</tbody></table>
                  </article>))}
                {!prices && <p className="muted">Connect to load the price table.</p>}
              </div>
            </section>
          )}

          {page === "API Explorer" && (
            <section className="fade-in">
              <div className="page-title"><div><span className="eyebrow">VERSIONED CONTRACTS / OPENAPI 3.1</span><h1>API Explorer</h1>
                <p>Every operation below is loaded from the running backend's OpenAPI schema.</p></div>
                <a className="secondary" href="/docs" target="_blank" rel="noreferrer">Open Swagger <ExternalLink size={14} /></a></div>
              <div className="notice">Send X-API-Key on protected routes. Send an Idempotency-Key on batch ingest to make retries replay instead of recount.</div>
              <div className="api-list">
                {operations.map((operation) => (
                  <article className="card api-row" key={`${operation.method}${operation.path}`}>
                    <span className={`http-method ${operation.method}`}>{operation.method.toUpperCase()}</span>
                    <div><code>{operation.path}</code><p>{operation.summary}</p></div><Braces size={18} className="muted" />
                  </article>
                ))}
              </div>
              <button className="primary" onClick={() => setSwagger(!swagger)}>{swagger ? "Hide" : "Show"} interactive Swagger</button>
              {swagger && <iframe className="swagger-frame" title="Interactive Swagger API documentation" src="/docs" />}
              <div className="knowledge-grid api-examples">
                <article className="card"><h2>Ingest a batch</h2><pre>{JSON.stringify({
                  events: [{ event_id: "meter-0001", agent_id: "planner", task_id: "t-101", feature: "chat",
                    meter: "input_tokens", model: "fixture-large", quantity: "1200", occurred_at: "2026-12-01T10:00:00Z" }],
                }, null, 2)}</pre></article>
                <article className="card"><h2>Actionable failure codes</h2>
                  <p><b>401</b> AUTHENTICATION_REQUIRED</p><p><b>403</b> ROLE_REQUIRED / TENANT_SCOPE_DENIED</p>
                  <p><b>404</b> SCENARIO_NOT_FOUND / MODULE_NOT_ALLOWED</p><p><b>409</b> IDEMPOTENCY_CONFLICT / IDEMPOTENCY_IN_PROGRESS</p>
                  <p><b>422</b> VALIDATION_FAILED / FAULT_INJECTION_DISABLED</p><p><b>429</b> CAPACITY_EXHAUSTED</p>
                  <p><b>502</b> UNKNOWN_REMOTE_OUTCOME</p><p><b>503</b> DATABASE_UNAVAILABLE</p><p><b>504</b> DEPENDENCY_TIMEOUT</p></article>
              </div>
            </section>
          )}

          {KNOWLEDGE_PAGES.includes(page) && page !== "API Explorer" && (
            <Knowledge page={page} module={module} setModule={setModule} source={source} />
          )}
          {page === "From the Book" && <BookLink />}
          {page === QUIZ_PAGE && <Quiz />}
          <footer><span>P45 / Cost Attribution Pipeline</span><span>Learning project. Fixture prices; no live Azure calls; no production certification.</span></footer>
        </main>
      </div>
    </div>
  );
}
