/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ["Manrope", "Inter", "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ["JetBrains Mono", "ui-monospace", "SFMono-Regular", "monospace"],
      },
      colors: {
        canvas: "var(--bg-app)",
        sidebar: "var(--bg-sidebar)",
        surface: "var(--bg-card)",
        elevated: "var(--bg-elevated)",
        input: "var(--bg-input)",
        subtle: "var(--bg-subtle)",
        ink: "var(--text-primary)",
        muted: "var(--text-secondary)",
        faint: "var(--text-muted)",
        brand: "var(--accent)",
        "brand-hover": "var(--accent-hover)",
        "brand-contrast": "var(--accent-contrast)",
        "accent-soft": "var(--accent-soft)",
        gold: "var(--gold)",
        line: "var(--border)",
        positive: "var(--positive)",
        "positive-soft": "var(--positive-soft)",
        negative: "var(--negative)",
        "negative-soft": "var(--negative-soft)",
        warning: "var(--warning)",
        "warning-soft": "var(--warning-soft)",
        overlay: "var(--overlay)",
      },
      borderColor: {
        DEFAULT: "var(--border)",
      },
      boxShadow: {
        card: "var(--shadow-card)",
      },
    },
  },
  plugins: [],
};
