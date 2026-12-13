import { useEffect, useMemo, useState } from "react";
import { useAuth } from "../auth/AuthContext.jsx";
import { DEMO_MODE } from "../config/demoMode.js";
import usePageMeta from "../app/usePageMeta.js";
import { buildEvaluationViewModel, MODULE_STATUS } from "../../ModelEvaluationView.mjs";

const PAGE_META = [
  "Model Evaluation | KubIQ",
  "Evaluation results and performance summaries for KubIQ's machine learning modules.",
];

const STATUS_TONE = {
  [MODULE_STATUS.EVALUATED]: "chip chip-positive",
  [MODULE_STATUS.PARTIAL]: "chip chip-warning",
  [MODULE_STATUS.PENDING]: "chip chip-neutral",
};

export default function ModelEvaluation() {
  return DEMO_MODE ? <DemoModelEvaluation /> : <ApiModelEvaluation />;
}

function DemoModelEvaluation() {
  usePageMeta(...PAGE_META);

  return (
    <div className="space-y-6">
      <header>
        <p className="eyebrow-demo">Preview mode · unavailable</p>
        <h1 className="page-title mt-1.5">Model Evaluation</h1>
        <p className="page-subtitle">{PAGE_META[1]}</p>
      </header>
      <section className="card p-6">
        <p className="text-sm font-semibold text-ink">Evaluation metrics are unavailable in Preview Mode</p>
        <p className="mt-2 text-sm leading-6 text-muted">
          Preview Mode stays offline with synthetic data, so no model scores are shown or invented here. Run KubIQ in normal mode to read the saved canonical evaluation results.
        </p>
      </section>
    </div>
  );
}

function ApiModelEvaluation() {
  const { client } = useAuth();
  usePageMeta(...PAGE_META);

  const [reloadKey, setReloadKey] = useState(0);
  const [state, setState] = useState({ loading: true, error: "", metrics: null });

  useEffect(() => {
    let cancelled = false;
    setState({ loading: true, error: "", metrics: null });
    client.getMetrics().then(
      (payload) => {
        if (!cancelled) setState({ loading: false, error: "", metrics: payload });
      },
      (failure) => {
        if (!cancelled) {
          setState({
            loading: false,
            error: failure?.message || "KubIQ could not load the saved evaluation metrics.",
            metrics: null,
          });
        }
      },
    );
    return () => { cancelled = true; };
  }, [client, reloadKey]);

  const view = useMemo(
    () => (state.metrics ? buildEvaluationViewModel(state.metrics) : null),
    [state.metrics],
  );

  return (
    <div className="space-y-6">
      <header>
        <p className="eyebrow">Model performance</p>
        <h1 className="page-title mt-1.5">Model Evaluation</h1>
        <p className="page-subtitle">{PAGE_META[1]}</p>
      </header>

      {state.loading && (
        <p className="card p-6 text-sm text-muted" role="status">Loading evaluation metrics…</p>
      )}

      {!state.loading && state.error && (
        <section className="card p-6" role="alert">
          <p className="text-sm font-semibold text-ink">Evaluation metrics could not be loaded</p>
          <p className="mt-2 text-sm text-muted">{state.error}</p>
          <button type="button" className="btn btn-secondary mt-4" onClick={() => setReloadKey((key) => key + 1)}>
            Retry
          </button>
        </section>
      )}

      {view && (
        <>
          {!view.hasMetrics && (
            <section className="card p-6">
              <p className="text-sm font-semibold text-ink">No evaluation metrics are available</p>
              <p className="mt-2 text-sm text-muted">
                The saved metrics artifact contains no validated results yet. Nothing is simulated here.
              </p>
            </section>
          )}

          <section className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4" aria-label="Evaluation summary">
            <KpiCard label="Evaluation modules" value={view.kpis.total} note="Registered pipeline modules" />
            <KpiCard label="Evaluated" value={view.kpis.evaluated} note="E1 — Email classification" />
            <KpiCard label="Partially evaluated" value={view.kpis.partial} note="E2 — Transaction extraction" />
            <KpiCard label="Not Evaluated" value={view.kpis.pending} note="E3–E8 have no saved result" />
          </section>

          <section className="space-y-4" aria-labelledby="evaluation-results-heading">
            <div>
              <h2 id="evaluation-results-heading" className="text-lg font-semibold text-ink">Evaluation results</h2>
              <p className="mt-1 text-sm leading-6 text-muted">
                Modules appear in experiment order. Metric details are shown only where validated evidence is saved.
              </p>
            </div>

            {view.modules
              .filter((module) => module.status !== MODULE_STATUS.PENDING)
              .map((module) => <EvaluatedModule key={module.id} module={module} />)}

            <PendingModules modules={view.modules.filter((module) => module.status === MODULE_STATUS.PENDING)} />
          </section>

          <Panel
            title="Evaluation methodology"
            description="How the saved evaluation was set up. Procedure only, from the project evaluation reports."
          >
            <dl className="grid gap-x-8 gap-y-4 sm:grid-cols-2">
              {view.methodology.map((entry) => (
                <div key={entry.label}>
                  <dt className="text-xs font-semibold uppercase tracking-wide text-muted">{entry.label}</dt>
                  <dd className="mt-1 text-sm leading-6 text-ink">{entry.text}</dd>
                </div>
              ))}
            </dl>
          </Panel>

          <Panel
            title="Metric glossary"
            description="Short definitions for the metrics used on this page."
          >
            <dl className="grid gap-x-8 gap-y-3 sm:grid-cols-2">
              {view.glossary.map((entry) => (
                <div key={entry.term}>
                  <dt className="text-sm font-semibold text-ink">{entry.term}</dt>
                  <dd className="mt-0.5 text-sm leading-6 text-muted">{entry.definition}</dd>
                </div>
              ))}
            </dl>
          </Panel>

          <section className="card p-5" aria-labelledby="provenance-heading" id="provenance">
            <h2 id="provenance-heading" className="text-base font-semibold text-ink">Provenance</h2>
            <p className="mt-1 text-sm leading-6 text-muted">
              Saved values from the metrics artifact, grouped by the experiment they belong to.
            </p>
            <div className="mt-4 grid gap-5 lg:grid-cols-3">
              {view.provenanceGroups.map((group) => (
                <div key={group.title} className="rounded-xl border border-line bg-subtle p-4">
                  <p className="eyebrow">{group.title}</p>
                  <dl className="mt-2 space-y-2">
                    {group.rows.map((row) => (
                      <div key={row.label}>
                        <dt className="text-xs text-muted">{row.label}</dt>
                        <dd
                          className={`mt-0.5 break-all text-sm font-medium text-ink ${row.mono ? "mono text-xs" : ""}`}
                          title={row.value}
                        >
                          {row.value}
                        </dd>
                        {row.detail && <dd className="mono mt-0.5 text-[11px] text-faint">{row.detail}</dd>}
                      </div>
                    ))}
                  </dl>
                </div>
              ))}
            </div>
          </section>

          <section className="card p-5" aria-labelledby="limitations-heading">
            <h2 id="limitations-heading" className="text-base font-semibold text-ink">Limitations</h2>
            <p className="mt-1 text-sm leading-6 text-muted">
              These limits apply to every result above. Read them before you rely on a score.
            </p>
            <ul className="mt-3 space-y-2 text-sm leading-6 text-muted">
              {view.limitations.map((note) => (
                <li key={note} className="flex gap-2">
                  <span aria-hidden="true" className="text-faint">•</span>
                  <span>{note}</span>
                </li>
              ))}
            </ul>
          </section>
        </>
      )}
    </div>
  );
}

function KpiCard({ label, value, note }) {
  return (
    <div className="card p-5">
      <p className="eyebrow">{label}</p>
      <p className="mt-2 text-3xl font-bold tracking-tight text-ink tabular-nums">{value}</p>
      <p className="mt-1 text-xs text-muted">{note}</p>
    </div>
  );
}

function Panel({ title, description, children }) {
  const [open, setOpen] = useState(false);
  const panelId = `panel-${title.toLowerCase().replace(/[^a-z0-9]+/g, "-")}`;
  return (
    <section className="card p-5">
      <button
        type="button"
        className="flex w-full items-start justify-between gap-3 text-left"
        aria-expanded={open}
        aria-controls={panelId}
        onClick={() => setOpen((value) => !value)}
      >
        <span>
          <span className="block text-base font-semibold text-ink">{title}</span>
          <span className="mt-1 block text-sm leading-6 text-muted">{description}</span>
        </span>
        <span aria-hidden="true" className="mt-1 shrink-0 text-muted">{open ? "−" : "+"}</span>
      </button>
      {open && <div id={panelId} className="mt-4 border-t border-line pt-4">{children}</div>}
    </section>
  );
}

function EvaluatedModule({ module }) {
  return (
    <article className="card p-5" aria-labelledby={`module-${module.id}`}>
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <p className="text-xs font-bold uppercase tracking-wider text-brand">{module.id}</p>
          <h3 id={`module-${module.id}`} className="mt-1 text-base font-semibold text-ink">{module.name}</h3>
          <p className="mt-1 text-sm leading-6 text-muted">{module.description}</p>
        </div>
        <span className={STATUS_TONE[module.status] ?? "chip chip-neutral"}>{module.status}</span>
      </div>

      {module.comparison && (
        <div className="mt-4 overflow-x-auto rounded-xl border border-line">
          <table className="w-full min-w-[520px] text-left text-sm">
            <caption className="sr-only">{module.name} standard and heavy-noise comparison</caption>
            <thead className="bg-subtle text-xs font-semibold uppercase tracking-wide text-muted">
              <tr>
                <th scope="col" className="p-3.5">Metric</th>
                <th scope="col" className="p-3.5">Standard validation</th>
                <th scope="col" className="border-l border-line p-3.5">Heavy-noise subgroup</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line">
              {module.comparison.rows.map((row) => (
                <tr key={row.label}>
                  <th scope="row" className="p-3.5 font-medium text-muted">{row.label}</th>
                  <td className="p-3.5 font-semibold tabular-nums text-ink">{row.standard}</td>
                  <td className="border-l border-line p-3.5 font-semibold tabular-nums text-ink">{row.heavy}</td>
                </tr>
              ))}
              <tr>
                <th scope="row" className="p-3.5 font-medium text-muted">{module.comparison.supports.label}</th>
                <td className="p-3.5 tabular-nums text-ink">{module.comparison.supports.standard}</td>
                <td className="border-l border-line p-3.5 tabular-nums text-ink">{module.comparison.supports.heavy}</td>
              </tr>
            </tbody>
          </table>
        </div>
      )}

      {module.table && (
        <div className="mt-4 overflow-x-auto rounded-xl border border-line">
          <table className="data-table min-w-[940px]">
            <caption className="sr-only">{module.name} field-level extraction results</caption>
            <thead>
              {module.table.groups.length > 0 && (
                <tr>
                  <th scope="col" rowSpan={2} className="sticky left-0 z-10 border-r border-line bg-surface">Field</th>
                  {module.table.groups.map((group) => (
                    <th
                      key={group.label}
                      scope="colgroup"
                      colSpan={group.span}
                      className="border-l border-line text-center"
                    >
                      {group.label}
                    </th>
                  ))}
                </tr>
              )}
              <tr>
                {module.table.groups.length === 0 && <th scope="col">Metric</th>}
                {module.table.columns.map((column, index) => (
                  <th
                    key={`${column}-${index}`}
                    scope="col"
                    className={`text-right ${module.table.groups.length > 0 && index === 4 ? "border-l border-line" : ""}`}
                  >
                    {column}
                  </th>
                ))}
              </tr>
            </thead>
            <tbody>
              {module.table.rows.map((row) => (
                <tr key={row[0]}>
                  {row.map((cell, index) => (
                    index === 0
                      ? (
                        <th key={index} scope="row" className="sticky left-0 z-10 bg-surface font-medium text-ink">
                          {cell}
                        </th>
                      )
                      : (
                        <td
                          key={index}
                          className={`whitespace-nowrap text-right tabular-nums ${module.table.groups.length > 0 && index === 5 ? "border-l border-line" : ""}`}
                        >
                          {cell}
                        </td>
                      )
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}

      {module.supportNote && (
        <p className="mt-2 text-xs leading-5 text-muted">{module.supportNote}</p>
      )}

      {module.notes.length > 0 && (
        <ul className="mt-3 space-y-1 text-xs leading-5 text-muted">
          {module.notes.map((note) => <li key={note}>• {note}</li>)}
        </ul>
      )}
    </article>
  );
}

function PendingModules({ modules }) {
  if (modules.length === 0) return null;
  return (
    <section className="card p-5" aria-labelledby="not-evaluated-heading">
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div className="min-w-0">
          <h2 id="not-evaluated-heading" className="text-base font-semibold text-ink">Not yet evaluated</h2>
          <p className="mt-1 text-sm leading-6 text-muted">
            These modules are present in the pipeline, but no validated evaluation results are currently saved for them.
          </p>
        </div>
        <span className="chip chip-neutral whitespace-nowrap">{modules.length} modules</span>
      </div>
      <ul className="mt-3 divide-y divide-line">
        {modules.map((module) => (
          <li key={module.id} className="grid grid-cols-[auto_1fr_auto] items-start gap-x-3 gap-y-1 py-3">
            <span className="inline-flex h-6 min-w-[2.75rem] items-center justify-center rounded-md border border-line bg-subtle px-1.5 text-xs font-bold tracking-wider text-ink">
              {module.id}
            </span>
            <h3 className="min-w-0 self-center text-sm font-semibold leading-6 text-ink">{module.name}</h3>
            <span className={`${STATUS_TONE[MODULE_STATUS.PENDING]} shrink-0 justify-self-end whitespace-nowrap`}>
              {module.status}
            </span>
            <p className="col-span-2 col-start-2 text-sm leading-6 text-muted">{module.description}</p>
          </li>
        ))}
      </ul>
    </section>
  );
}
