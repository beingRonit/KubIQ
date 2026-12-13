import { useMemo, useSyncExternalStore } from "react";
const dateKey = (date) => `${date.getFullYear()}-${String(date.getMonth() + 1).padStart(2, "0")}-${String(date.getDate()).padStart(2, "0")}`;
const fromKey = (key) => {
  const [year = 1970, month = 1, day = 1] = key.split("-").map(Number);
  return new Date(year, month - 1, day);
};
const subscribeToday = (notify) => {
  let timer = 0;
  const schedule = () => {
    const now = /* @__PURE__ */ new Date();
    const nextMidnight = new Date(now.getFullYear(), now.getMonth(), now.getDate() + 1);
    timer = window.setTimeout(() => {
      notify();
      schedule();
    }, nextMidnight.getTime() - now.getTime() + 1e3);
  };
  const onVisible = () => {
    if (document.visibilityState === "visible") notify();
  };
  schedule();
  document.addEventListener("visibilitychange", onVisible);
  window.addEventListener("focus", notify);
  return () => {
    window.clearTimeout(timer);
    document.removeEventListener("visibilitychange", onVisible);
    window.removeEventListener("focus", notify);
  };
};
const readToday = () => dateKey(/* @__PURE__ */ new Date());
const serverToday = () => "";
export function useToday() {
  const key = useSyncExternalStore(subscribeToday, readToday, serverToday);
  return useMemo(() => key ? fromKey(key) : void 0, [key]);
}
