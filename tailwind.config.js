/** Design tokens live in src/index.css as CSS variables so light/dark switch in one place. */
const token = (name) => `rgb(var(--${name}) / <alpha-value>)`;

/** @type {import('tailwindcss').Config} */
export default {
  darkMode: "class",
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: {
        paper: token("paper"),
        surface: token("surface"),
        sunken: token("sunken"),
        ink: token("ink"),
        muted: token("muted"),
        line: token("line"),
        accent: token("accent"),
        "accent-soft": token("accent-soft"),
        "accent-ink": token("accent-ink"),
        indigo: token("indigo"),
        cyan: token("cyan"),
        "cyan-soft": token("cyan-soft"),
        coral: token("coral"),
        "coral-soft": token("coral-soft"),
        mint: token("mint"),
        "mint-soft": token("mint-soft"),
        amber: token("amber"),
        rose: token("rose"),
        "rose-soft": token("rose-soft"),
      },
      fontFamily: {
        display: ['"Inter Variable"', "system-ui", "sans-serif"],
        sans: ['"Inter Variable"', "system-ui", "sans-serif"],
        mono: ['"JetBrains Mono Variable"', "ui-monospace", "monospace"],
      },
      boxShadow: {
        soft: "0 1px 2px rgb(var(--shadow) / 0.06), 0 8px 24px -12px rgb(var(--shadow) / 0.18)",
        lift: "0 2px 4px rgb(var(--shadow) / 0.08), 0 16px 32px -16px rgb(var(--shadow) / 0.28)",
      },
      borderRadius: { xl2: "1.25rem" },
    },
  },
  plugins: [],
};
