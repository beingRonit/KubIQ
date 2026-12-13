/**
 * Normalises the canonical `GET /api/v1/metrics` document into the eight-module
 * Model Evaluation view.
 *
 * Status, KPI counts and every card value are derived from this single view
 * model so the page cannot drift from the saved artifact. Missing values are
 * reported as "Not recorded"; a genuine numeric zero stays `0`.
 *
 * Experiment numbering follows the evaluation specification: E7 is bill-increase detection
 * and E8 is forecasting. An older frontend label ("E7 forecast MAE / RMSE")
 * swapped them and is superseded here.
 *
 * Only values present in the saved artifact are shown. Nothing is estimated,
 * averaged across fields, or filled in from documentation.
 */

export const MODULE_STATUS = {
  EVALUATED: "Evaluated",
  PARTIAL: "Partially Evaluated",
  PENDING: "Not Evaluated",
};

export const MODULE_DEFINITIONS = [
  {
    id: "E1",
    name: "Email Classification",
    description: "Classifies transaction-related emails from non-transaction emails.",
  },
  {
    id: "E2",
    name: "Transaction Extraction",
    description: "Extracts amount, date, merchant, reference ID, and other transaction fields.",
  },
  {
    id: "E3",
    name: "Expense Categorisation",
    description: "Categorises transactions and evaluates generalisation to unseen merchants.",
  },
  {
    id: "E4",
    name: "Deduplication & Refund Detection",
    description: "Detects duplicate transactions and identifies linked refunds.",
  },
  {
    id: "E5",
    name: "Recurring Payment Detection",
    description: "Identifies recurring transactions and estimates the next payment.",
  },
  {
    id: "E6",
    name: "Anomaly Detection",
    description: "Detects unusual spending and evaluates false-positive behaviour.",
  },
  {
    id: "E7",
    name: "Bill Increase Detection",
    description: "Detects increases in recurring bill amounts.",
  },
  {
    id: "E8",
    name: "Expense Forecasting",
    description: "Forecasts expenses using metrics such as MAE, RMSE and MASE.",
  },
];

/**
 * Documented evaluation procedure only. Sources:
 * docs/e1_v2_report.md, docs/e2_v2_report.md, docs/e1_e2_v2_evaluation_report.md
 * and the evaluation specification (noise levels).
 */
export const METHODOLOGY = [
  {
    label: "Dataset",
    text: "Synthetic emails made by generator 0.10.0 with seed 42. Each email has a known correct label and known correct field values.",
  },
  {
    label: "Split",
    text: "Whole sender families are held out: 28 train, 6 validation and 6 test families. This gives 63,175 train, 13,596 validation and 13,612 test email rows.",
  },
  {
    label: "Test protocol",
    text: "The E1 model and its decision threshold were chosen on the validation partition. The test partition was evaluated once, after the split and threshold were frozen.",
  },
  {
    label: "Standard validation",
    text: "The full held-out test partition, scored in that one test pass.",
  },
  {
    label: "Heavy-noise validation",
    text: "A subgroup of the same held-out test pass, not a separate test set. These emails carry broken HTML wrappers and a shortened body.",
  },
  {
    label: "Noise levels",
    text: "Clean emails add no noise. Moderate emails add typos and extra whitespace. Heavy emails add broken HTML and truncate the body text.",
  },
  {
    label: "Scope",
    text: "Every result describes this generator, split and model configuration. None of it measures real-world accuracy.",
  },
];

export const METRIC_GLOSSARY = [
  {
    term: "Macro-F1",
    definition: "The average F1 across classes, with every class given the same weight.",
  },
  {
    term: "Precision",
    definition: "Of the values the model predicted for a class, the share that were correct.",
  },
  {
    term: "Recall",
    definition: "Of the real examples of a class, the share the model found.",
  },
  {
    term: "F1",
    definition: "The harmonic mean of precision and recall. One score for both.",
  },
  {
    term: "MAE",
    definition: "Mean absolute error. The average size of a forecast error, in the same unit as the data.",
  },
  {
    term: "RMSE",
    definition: "Root mean squared error. A forecast error measure that gives large errors more weight than MAE.",
  },
  {
    term: "MASE",
    definition: "Mean absolute scaled error. A forecast error measure scaled against a simple baseline forecast.",
  },
];

const GENERIC_EXPERIMENTS = {
  E3: ["E3", "E3b"],
  E4: ["E4"],
  E5: ["E5"],
  E6: ["E6"],
  E7: ["E7"],
  E8: ["E8"],
};

const FIELD_LABELS = {
  amount_paise: "Amount",
  txn_date: "Date",
  direction: "Direction",
  merchant_norm: "Merchant",
  reference_id: "Reference ID",
};

const countFormatter = new Intl.NumberFormat("en-IN");

const isObject = (value) => Boolean(value) && typeof value === "object" && !Array.isArray(value);
const isFiniteNumber = (value) => typeof value === "number" && Number.isFinite(value);

export function displayMetric(value) {
  if (value === null || value === undefined || value === "") return "Not recorded";
  if (typeof value === "boolean") return value ? "Yes" : "No";
  if (typeof value === "number") return Number.isFinite(value) ? String(value) : "Not recorded";
  return String(value);
}

export function formatPercent(value) {
  if (!isFiniteNumber(value)) return "Not recorded";
  return `${(value * 100).toFixed(2)}%`;
}

export function formatCount(value) {
  if (!isFiniteNumber(value)) return "Not recorded";
  return countFormatter.format(value);
}

/**
 * Shortens a stored float for display (0.4000000000000001 -> "0.40").
 * The exact stored value is kept separately so the page can show both.
 */
export function formatThreshold(value) {
  if (!isFiniteNumber(value)) return { display: displayMetric(value), exact: null };
  const display = value.toFixed(2);
  const exact = String(value);
  const sameValue = Number(exact) === Number(display);
  return { display, exact: sameValue ? null : exact };
}

function sumSupport(support) {
  if (!Array.isArray(support) || support.length === 0) return undefined;
  if (support.some((value) => !isFiniteNumber(value))) return undefined;
  return support.reduce((total, value) => total + value, 0);
}

function hasNumericLeaf(value, depth = 0) {
  if (depth > 6) return false;
  if (isFiniteNumber(value)) return true;
  if (Array.isArray(value)) return value.some((child) => isFiniteNumber(child) || hasNumericLeaf(child, depth + 1));
  if (isObject(value)) return Object.values(value).some((child) => isFiniteNumber(child) || hasNumericLeaf(child, depth + 1));
  return false;
}

function flattenMetrics(value, prefix, rows = []) {
  if (rows.length >= 16) return rows;
  if (isFiniteNumber(value) || typeof value === "string" || typeof value === "boolean") {
    rows.push({ label: prefix, value: displayMetric(value) });
    return rows;
  }
  if (Array.isArray(value)) {
    if (value.every((child) => isFiniteNumber(child)) && value.length > 0) {
      rows.push({ label: prefix, value: value.map(displayMetric).join(", ") });
    }
    return rows;
  }
  if (isObject(value)) {
    for (const [key, child] of Object.entries(value)) {
      flattenMetrics(child, prefix ? `${prefix}.${key}` : key, rows);
      if (rows.length >= 16) break;
    }
  }
  return rows;
}

/** A two-class score is only valid when both classes have support. */
function validTwoClassResult(result) {
  if (!isObject(result) || !isFiniteNumber(result.macro_f1)) return false;
  if (!Array.isArray(result.support) || result.support.length !== 2) return false;
  return result.support.every((count) => isFiniteNumber(count) && count > 0);
}

function pendingModule(definition, note) {
  return {
    id: definition.id,
    name: definition.name,
    description: definition.description,
    status: MODULE_STATUS.PENDING,
    comparison: null,
    table: null,
    notes: note ? [note] : [],
  };
}

function buildE1(experiments) {
  const definition = MODULE_DEFINITIONS[0];
  const source = isObject(experiments.E1_v2?.synthetic_test)
    ? experiments.E1_v2.synthetic_test
    : isObject(experiments.E1?.synthetic_test)
      ? experiments.E1.synthetic_test
      : null;
  const standard = source ? (source.standard_test ?? source.standard) : null;
  const heavy = source ? (source.heavy_noise_test ?? source.heavy_noise) : null;
  const standardValid = validTwoClassResult(standard);
  const heavyValid = validTwoClassResult(heavy);

  if (!standardValid && !heavyValid) {
    return {
      ...pendingModule(
        definition,
        "No validated two-class email-classification result is saved for this module.",
      ),
      artifact: source,
    };
  }

  const rows = [
    { label: "Macro-F1", standard: formatPercent(standard?.macro_f1), heavy: formatPercent(heavy?.macro_f1) },
    { label: "Transaction precision", standard: formatPercent(standard?.precision?.[1]), heavy: formatPercent(heavy?.precision?.[1]) },
    { label: "Transaction recall", standard: formatPercent(standard?.recall?.[1]), heavy: formatPercent(heavy?.recall?.[1]) },
    { label: "Transaction F1", standard: formatPercent(standard?.f1?.[1]), heavy: formatPercent(heavy?.f1?.[1]) },
  ];

  const notes = [];
  if (!heavyValid) {
    notes.push("The heavy-noise validation result is not recorded for this module.");
  } else {
    notes.push("Heavy-noise results come from the same one-time held-out test pass. They cover a subgroup of the test emails, not a second test set.");
  }

  return {
    id: definition.id,
    name: definition.name,
    description: definition.description,
    status: standardValid && heavyValid ? MODULE_STATUS.EVALUATED : MODULE_STATUS.PARTIAL,
    comparison: {
      rows,
      supports: {
        label: "Hold-out emails",
        standard: formatCount(sumSupport(standard?.support) ?? source?.test_n),
        heavy: formatCount(sumSupport(heavy?.support) ?? source?.heavy_noise_n),
      },
    },
    table: null,
    notes,
    artifact: source,
  };
}

function buildE2(experiments) {
  const definition = MODULE_DEFINITIONS[1];
  const source = isObject(experiments.E2_v2?.synthetic_test)
    ? experiments.E2_v2.synthetic_test
    : isObject(experiments.E2?.synthetic_test)
      ? experiments.E2.synthetic_test
      : null;
  if (!source) return { ...pendingModule(definition), artifact: null };

  const standard = isObject(source.standard) ? source.standard : null;
  const heavy = isObject(source.heavy_noise)
    ? source.heavy_noise
    : isObject(source.heavy_noise_test)
      ? source.heavy_noise_test
      : null;
  const fields = [...new Set([
    ...Object.keys(standard ?? {}),
    ...Object.keys(heavy ?? {}),
  ])].filter((name) => isObject(standard?.[name]) || isObject(heavy?.[name]));

  if (fields.length === 0) return { ...pendingModule(definition), artifact: source };

  const rows = fields.map((name) => [
    FIELD_LABELS[name] ?? name,
    formatCount(standard?.[name]?.support),
    formatPercent(standard?.[name]?.precision),
    formatPercent(standard?.[name]?.recall),
    formatPercent(standard?.[name]?.f1),
    formatCount(heavy?.[name]?.support),
    formatPercent(heavy?.[name]?.precision),
    formatPercent(heavy?.[name]?.recall),
    formatPercent(heavy?.[name]?.f1),
  ]);

  const absentParts = [];
  for (const name of fields) {
    const standardAbsent = standard?.[name]?.absent_by_design;
    const heavyAbsent = heavy?.[name]?.absent_by_design;
    if (isFiniteNumber(standardAbsent) && standardAbsent > 0) absentParts.push(`${FIELD_LABELS[name] ?? name}: ${formatCount(standardAbsent)} standard`);
    if (isFiniteNumber(heavyAbsent) && heavyAbsent > 0) absentParts.push(`${FIELD_LABELS[name] ?? name}: ${formatCount(heavyAbsent)} heavy-noise`);
  }

  const supportNote = absentParts.length > 0
    ? `Support counts only emails where the field can exist. Absent by design: ${absentParts.join("; ")}. These emails are not counted as misses.`
    : "Support is the number of transaction emails where the field can exist in each subset.";

  const weakLabels = [];
  for (const name of fields) {
    const scores = [standard?.[name]?.f1, heavy?.[name]?.f1].filter(isFiniteNumber);
    if (scores.length > 0 && scores.some((score) => score < 0.8)) {
      weakLabels.push(FIELD_LABELS[name] ?? name);
    }
  }

  const notes = [
    "Field-level extraction results are saved; no single end-to-end extraction score is recorded.",
  ];
  if (weakLabels.length > 0) {
    notes.push(`Weaker fields needing improvement: ${weakLabels.join(", ")}. Merchant and Reference ID extraction are weakest, especially under heavy noise.`);
  }
  notes.push("The saved E2 evaluation predates the snippet change and does not validate the current extraction code.");

  return {
    id: definition.id,
    name: definition.name,
    description: definition.description,
    status: weakLabels.length > 0 ? MODULE_STATUS.PARTIAL : MODULE_STATUS.EVALUATED,
    comparison: null,
    table: {
      groups: [
        { label: "Standard validation", span: 4 },
        { label: "Heavy-noise subgroup", span: 4 },
      ],
      columns: ["Support", "Precision", "Recall", "F1", "Support", "Precision", "Recall", "F1"],
      rows,
    },
    supportNote,
    notes,
    artifact: source,
  };
}

function buildGeneric(definition, experiments) {
  const evidence = {};
  for (const key of GENERIC_EXPERIMENTS[definition.id] ?? [definition.id]) {
    const value = experiments[key];
    if (isObject(value) && hasNumericLeaf(value)) evidence[key] = value;
  }
  const keys = Object.keys(evidence);
  if (keys.length === 0) {
    return pendingModule(
      definition,
      "No validated evaluation result is saved for this module yet.",
    );
  }
  const rows = keys.flatMap((key) => flattenMetrics(evidence[key], key)).slice(0, 16);
  return {
    id: definition.id,
    name: definition.name,
    description: definition.description,
    status: MODULE_STATUS.EVALUATED,
    comparison: null,
    table: { groups: [], columns: ["Metric", "Value"], rows: rows.map((row) => [row.label, row.value]) },
    notes: [],
  };
}

export function buildEvaluationViewModel(metrics) {
  const experiments = isObject(metrics?.experiments) ? metrics.experiments : {};
  const modules = [
    buildE1(experiments),
    buildE2(experiments),
    ...MODULE_DEFINITIONS.slice(2).map((definition) => buildGeneric(definition, experiments)),
  ];

  const e1 = modules[0];
  const e2 = modules[1];
  const e1Artifact = isObject(e1.artifact) ? e1.artifact : null;
  const e2Artifact = isObject(e2.artifact) ? e2.artifact : null;
  const threshold = formatThreshold(e1Artifact?.threshold);

  const provenanceGroups = [
    {
      title: "Dataset",
      rows: [
        { label: "Dataset version", value: displayMetric(e1Artifact?.dataset_version ?? metrics?.generator?.version) },
        { label: "Generator seed", value: displayMetric(metrics?.seed) },
        { label: "Evaluation source", value: displayMetric(e1Artifact?.source ?? e2Artifact?.source) },
      ],
    },
    {
      title: "E1 — email classification",
      rows: [
        { label: "Model", value: displayMetric(e1Artifact?.model) },
        { label: "Decision threshold", value: threshold.display, detail: threshold.exact ? `Stored value ${threshold.exact}` : null },
        { label: "Split SHA-256", value: displayMetric(e1Artifact?.split_sha256), mono: true },
        { label: "Standard hold-out emails", value: formatCount(e1Artifact?.test_n) },
        { label: "Heavy-noise subgroup emails", value: formatCount(e1Artifact?.heavy_noise_n) },
      ],
    },
    {
      title: "E2 — transaction extraction",
      rows: [
        { label: "Dataset version", value: displayMetric(e2Artifact?.dataset_version) },
        { label: "Split SHA-256", value: displayMetric(e2Artifact?.split_sha256), mono: true },
        { label: "Standard test emails", value: formatCount(e2Artifact?.standard?.amount_paise?.support) },
        { label: "Heavy-noise subgroup emails", value: formatCount(e2Artifact?.heavy_noise?.amount_paise?.support) },
      ],
    },
  ].filter((group) => group.rows.some((row) => row.value !== "Not recorded") || group.rows.some((row) => row.detail));

  const limitations = [
    "All recorded scores come from synthetic evaluation data; they do not establish real-world accuracy.",
    "No real-data evaluation result is approved, so every real-data field in the artifact stays empty.",
    "Only five of the 40 sender families contain negative examples, so the negative-class evidence comes from few independent families.",
  ];
  const legacyE1 = experiments.E1?.synthetic_test;
  if (isObject(legacyE1) && !(isObject(legacyE1.metrics) && validTwoClassResult(legacyE1.metrics))) {
    limitations.push(
      "An earlier E1 test partition contained no non-transaction examples, so its single-class macro-F1 is excluded from this dashboard.",
    );
  }
  if (e2.status === MODULE_STATUS.PARTIAL) {
    limitations.push(
      "Transaction extraction is only partially evaluated: merchant and reference-ID extraction remain weak, especially under heavy noise.",
    );
  }
  if (isObject(e2.table)) {
    limitations.push(
      "The saved E2 metrics predate the snippet change and do not validate the current extraction code.",
    );
  }

  const evaluated = modules.filter((module) => module.status === MODULE_STATUS.EVALUATED).length;
  const partial = modules.filter((module) => module.status === MODULE_STATUS.PARTIAL).length;
  const pending = modules.filter((module) => module.status === MODULE_STATUS.PENDING).length;

  return {
    modules,
    kpis: { total: modules.length, evaluated, partial, pending },
    hasMetrics: evaluated + partial > 0,
    provenanceGroups,
    methodology: METHODOLOGY,
    glossary: METRIC_GLOSSARY,
    limitations,
  };
}
