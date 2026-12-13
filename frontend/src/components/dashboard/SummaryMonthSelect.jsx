import { useId } from "react";
import Select from "../ui/Select.jsx";
import { formatMonthKey } from "../../lib/month-format.js";

/**
 * Summary-month listbox built on the shared Select. The selected value stays the
 * raw `YYYY-MM` key that the rest of the app uses; only the visible label is
 * formatted, so the displayed year always comes from the selected value.
 */
export default function SummaryMonthSelect({
  value,
  months,
  onChange,
  label = "Summary month",
}) {
  const labelId = useId();
  const options = (months ?? []).map((month) => ({
    value: month,
    label: formatMonthKey(month),
  }));

  return (
    <div className="flex items-center gap-2 text-xs font-medium text-muted">
      <span id={labelId}>{label}</span>
      <Select
        aria-labelledby={labelId}
        value={value}
        onChange={onChange}
        options={options}
        placeholder="Select month"
        align="end"
      />
    </div>
  );
}
