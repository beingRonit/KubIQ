/**
 * Model Evaluation component factory.
 *
 * The repository currently has no frontend shell or React dependency. The host
 * application supplies its React runtime; the component fetches the documented
 * canonical metrics endpoint and renders only aggregate evaluation metadata.
 */
export const METRICS_ENDPOINT = "/api/v1/metrics";

export async function fetchCanonicalMetrics(fetchImpl = globalThis.fetch) {
  if (typeof fetchImpl !== "function") throw new Error("Fetch is unavailable");
  const response = await fetchImpl(METRICS_ENDPOINT, { method: "GET" });
  if (!response?.ok) throw new Error(`Metrics request failed (${response?.status ?? "network error"})`);
  const payload = await response.json();
  if (!payload || typeof payload !== "object" || Array.isArray(payload)) {
    throw new Error("Metrics endpoint returned an invalid document");
  }
  if (Object.hasOwn(payload, "experiments") &&
      (!payload.experiments || typeof payload.experiments !== "object" || Array.isArray(payload.experiments))) {
    throw new Error("Metrics endpoint returned invalid experiments data");
  }
  return payload;
}

const format = (value) => {
  if (value === null || value === undefined || value === "") return "Not recorded";
  if (Array.isArray(value)) return value.map(format).join(", ");
  if (typeof value === "object") return JSON.stringify(value);
  return String(value);
};

const flatten = (value, prefix = "") => {
  if (!value || typeof value !== "object" || Array.isArray(value)) {
    return prefix ? [[prefix, value]] : [];
  }
  return Object.entries(value).flatMap(([key, child]) =>
    flatten(child, prefix ? `${prefix}.${key}` : key));
};

function table(React, title, columns, rows, emptyText = "No saved metrics for this experiment.") {
  const h = React.createElement;
  const head = h("thead", null,
    h("tr", null, ...columns.map((column) => h("th", { key: column }, column))));
  const bodyRows = rows.map((row, rowIndex) => {
    const cells = row.map((value, columnIndex) =>
      h("td", { key: `${rowIndex}-${columnIndex}` }, format(value)));
    return h("tr", { key: `${title}-${rowIndex}` }, ...cells);
  });
  const body = h("tbody", null, ...bodyRows);
  return h("section", { className: "model-eval-section", key: title },
    h("h2", null, title),
    rows.length === 0
      ? h("p", { className: "model-eval-empty" }, emptyText)
      : h("div", { className: "model-eval-table-wrap" },
        h("table", { className: "model-eval-table" }, head, body)));
}

function classRows(result) {
  if (!result || !Array.isArray(result.support)) return [];
  return ["Non-transaction", "Transaction"].map((label, index) => [
    label,
    result.support[index],
    result.precision?.[index],
    result.recall?.[index],
    result.f1?.[index],
  ]);
}

function e2Rows(fields) {
  if (!fields || typeof fields !== "object") return [];
  return Object.entries(fields).map(([name, metric]) => [
    name, metric?.support, metric?.absent_by_design, metric?.precision, metric?.recall, metric?.f1,
    metric?.correct, metric?.missed, metric?.false_positive,
  ]);
}

function sumSupport(values) {
  if (!Array.isArray(values) || values.some((value) => typeof value !== "number" || !Number.isFinite(value))) {
    return undefined;
  }
  return values.reduce((total, value) => total + value, 0);
}

function genericRows(experiment) {
  if (experiment === null || experiment === undefined) return [];
  return flatten(experiment).map(([name, value]) => [name, value]);
}

function stressRows(experiment) {
  if (!experiment || typeof experiment !== "object") return [];
  const found = {};
  const visit = (value, path = "") => {
    if (!value || typeof value !== "object" || Array.isArray(value)) return;
    for (const [key, child] of Object.entries(value)) {
      const next = path ? `${path}.${key}` : key;
      if (/(?:stress|cross.?author)/i.test(key)) found[next] = child;
      else visit(child, next);
    }
  };
  visit(experiment);
  return genericRows(found);
}

export function createModelEvaluationComponent(React, fetchImpl = globalThis.fetch) {
  const h = React.createElement;

  return function ModelEvaluation() {
    const [state, setState] = React.useState({ loading: true, error: null, metrics: null });
    React.useEffect(() => {
      let active = true;
      fetchCanonicalMetrics(fetchImpl).then(
        (metrics) => { if (active) setState({ loading: false, error: null, metrics }); },
        (error) => { if (active) setState({ loading: false, error: String(error?.message ?? error), metrics: null }); },
      );
      return () => { active = false; };
    }, []);

    if (state.loading) return h("main", { className: "model-evaluation", "aria-busy": "true" },
      h("h1", null, "Model Evaluation"), h("p", null, "Loading evaluation metrics…"));
    if (state.error) return h("main", { className: "model-evaluation", role: "alert" },
      h("h1", null, "Model Evaluation"), h("p", null, `Unable to load metrics: ${state.error}`));

    const metrics = state.metrics;
    const experiments = metrics?.experiments ?? {};
    if (!experiments || typeof experiments !== "object" || Array.isArray(experiments) ||
        !Object.values(experiments).some((value) => value !== null && value !== undefined)) {
      return h("main", { className: "model-evaluation" }, h("h1", null, "Model Evaluation"),
        h("p", { className: "model-eval-empty" }, "No evaluation metrics are available."));
    }

    const e1 = experiments.E1_v2?.synthetic_test ?? experiments.E1?.synthetic_test;
    const e2 = experiments.E2_v2?.synthetic_test ?? experiments.E2?.synthetic_test;
    const e1Standard = e1?.standard_test ?? e1?.standard;
    const e1Heavy = e1?.heavy_noise_test ?? e1?.heavy_noise;
    const e2Standard = e2?.standard;
    const e2Heavy = e2?.heavy_noise ?? e2?.heavy_noise_test;
    const metadata = [
      ["Dataset version", e1?.dataset_version ?? e2?.dataset_version ?? metrics.generator?.version],
      ["Model", e1?.model],
      ["Threshold", e1?.threshold],
      ["Split SHA-256", e1?.split_sha256 ?? e2?.split_sha256],
      ["E1 standard support", e1?.test_n ?? sumSupport(e1Standard?.support)],
      ["E1 heavy-noise support", e1?.heavy_noise_n ?? sumSupport(e1Heavy?.support)],
      ["E2 standard transaction support", e2Standard?.amount_paise?.support],
      ["E2 heavy-noise transaction support", e2Heavy?.amount_paise?.support],
      ["Evaluation source", e1?.source ?? e2?.source ?? "Not recorded"],
    ];
    const summaryRows = metadata.map(([name, value]) => [name, value]);
    const e1Columns = ["Class", "Support", "Precision", "Recall", "F1"];
    const e2Columns = ["Field", "Support", "Absent by design", "Precision", "Recall", "F1", "Correct", "Missed", "False positive"];
    const genericColumns = ["Metric", "Value"];

    return h("main", { className: "model-evaluation" },
      h("header", { className: "model-eval-header" },
        h("h1", null, "Model Evaluation"),
        h("p", { className: "model-eval-scope" }, "Synthetic evaluation only. These results do not establish real-world performance.")),
      table(React, "Evaluation metadata", ["Item", "Value"], summaryRows),
      table(React, "E1 standard", e1Columns, classRows(e1Standard)),
      h("p", { className: "model-eval-summary" }, `Macro-F1: ${format(e1Standard?.macro_f1)}; confusion matrix: ${format(e1Standard?.confusion_matrix)}`),
      table(React, "E1 heavy-noise", e1Columns, classRows(e1Heavy)),
      h("p", { className: "model-eval-summary" }, `Macro-F1: ${format(e1Heavy?.macro_f1)}; confusion matrix: ${format(e1Heavy?.confusion_matrix)}`),
      table(React, "E2 standard field metrics", e2Columns, e2Rows(e2Standard)),
      table(React, "E2 heavy-noise field metrics", e2Columns, e2Rows(e2Heavy)),
      table(React, "E1 unseen-family stress", genericColumns,
        stressRows(experiments.E1_v2 ?? experiments.E1)),
      table(React, "E2 unseen-family stress", genericColumns,
        stressRows(experiments.E2_v2 ?? experiments.E2)),
      table(React, "E3 vs E3b", genericColumns,
        genericRows({ E3: experiments.E3, E3b: experiments.E3b })),
      table(React, "E4 hard-negative false-merge rate", genericColumns, genericRows(experiments.E4)),
      table(React, "E5 skipped-month recall", genericColumns, genericRows(experiments.E5)),
      table(React, "E6 false-positive rate", genericColumns, genericRows(experiments.E6)),
      table(React, "E7 forecast MAE / RMSE", genericColumns, genericRows(experiments.E7)),
      h("aside", { className: "model-eval-limitations" },
        h("h2", null, "Limitations"),
        h("ul", null,
          h("li", null, "Synthetic results only; real-data evaluation is not available."),
          h("li", null, "The original E1 test partition had no negative examples; its result is historical and not a valid two-class score."),
          h("li", null, "Unseen-family stress results are shown only if present in the canonical metrics response."),
        )),
    );
  };
}
