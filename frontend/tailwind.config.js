/** @type {import('tailwindcss').Config} */
export default {
  darkMode: ["class"],
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Geist Variable"', "ui-sans-serif", "system-ui", "sans-serif"],
        mono: ['"Geist Mono Variable"', "ui-monospace", "monospace"],
      },
      colors: {
        background: "var(--background)",
        surface: "var(--surface)",
        brand: "var(--brand)",
        glow: "var(--glow)",
        forecast: "var(--forecast)",
        signal: "var(--signal)",
        amber: "var(--signal)",
        hairline: "var(--hairline)",
        foreground: "var(--foreground)",
        card: "var(--card)",
        popover: "var(--popover)",
        muted: "var(--muted)",
        "muted-foreground": "var(--muted-foreground)",
        destructive: "var(--destructive)",
        border: "var(--hairline)",
        ring: "var(--glow)",
      },
    },
  },
  plugins: [],
};
