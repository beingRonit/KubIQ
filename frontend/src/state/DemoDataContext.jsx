import { createContext, useContext, useReducer } from "react";
import { createInitialDemoState, demoDataReducer } from "./demoState.js";

const DemoDataContext = createContext(null);

export function DemoDataProvider({ children }) {
  const [state, dispatch] = useReducer(demoDataReducer, undefined, createInitialDemoState);
  return <DemoDataContext.Provider value={{ ...state, dispatch }}>{children}</DemoDataContext.Provider>;
}

export function useDemoData() {
  const value = useContext(DemoDataContext);
  if (!value) throw new Error("useDemoData must be used within DemoDataProvider");
  return value;
}
