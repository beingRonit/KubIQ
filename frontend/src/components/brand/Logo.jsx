import { Link } from "react-router-dom";
import { useTheme } from "../../state/ThemeContext.jsx";
import darkLogo from "../../../kubiq-dark_transparent.png";
import lightLogo from "../../../kubiq-light_transparent.png";

/**
 * KubIQ brand logo lockup. The supplied transparent artwork is the brand mark
 * only (no wordmark in the image), so the `KubIQ` wordmark is rendered as text
 * beside it when expanded. kubiq-light_transparent.png (navy artwork) serves
 * the light theme and kubiq-dark_transparent.png (light artwork) serves the
 * dark theme; the variant follows the active theme so switching updates the
 * logo immediately. Collapsed shows only the compact mark.
 */
export default function Logo({ collapsed = false, onNavigate, className = "" }) {
  const { theme } = useTheme();
  const src = theme === "dark" ? darkLogo : lightLogo;
  const size = collapsed ? "h-6 w-6" : "h-8 w-auto";

  return (
    <Link
      to="/"
      onClick={onNavigate}
      aria-label="KubIQ Dashboard"
      className={`inline-flex min-w-0 max-w-full items-center gap-2.5 rounded-lg ${className}`}
    >
      <img
        src={src}
        alt="KubIQ logo"
        width={theme === "dark" ? 1171 : 1007}
        height={theme === "dark" ? 1171 : 1007}
        decoding="async"
        className={`${size} shrink-0 object-contain`}
      />
      {!collapsed && (
        <span className="shrink-0 whitespace-nowrap text-xl font-extrabold leading-none tracking-tight">
          <span className="text-ink">Kub</span>
          <span className="text-brand">IQ</span>
        </span>
      )}
    </Link>
  );
}
