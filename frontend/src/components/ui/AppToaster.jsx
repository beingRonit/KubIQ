import { Toaster } from "sileo";
import { useTheme } from "../../state/ThemeContext.jsx";

export default function AppToaster() {
  const { theme } = useTheme();
  // sileo inverts the theme: its "light" theme renders a dark toast and
  // its "dark" theme renders a light toast. Invert so the toast matches
  // the application theme instead of contrasting with it.
  const toastTheme = theme === "dark" ? "light" : "dark";
  return <Toaster position="top-right" theme={toastTheme} />;
}
