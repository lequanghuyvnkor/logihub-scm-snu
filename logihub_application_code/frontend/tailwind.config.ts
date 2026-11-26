import type { Config } from "tailwindcss";

const config: Config = {
  content: [
    "./src/pages/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/components/**/*.{js,ts,jsx,tsx,mdx}",
    "./src/app/**/*.{js,ts,jsx,tsx,mdx}",
  ],
  theme: {
    extend: {
      colors: {
        background: "rgb(var(--ui-bg) / <alpha-value>)",
        foreground: "rgb(var(--ui-fg) / <alpha-value>)",
        logihub: {
          900: "rgb(var(--ui-900) / <alpha-value>)",
          800: "rgb(var(--ui-800) / <alpha-value>)",
          700: "rgb(var(--ui-700) / <alpha-value>)",
          dark: "rgb(var(--ui-dark) / <alpha-value>)",
          panel: "rgb(var(--ui-panel) / <alpha-value>)",
          border: "rgb(var(--ui-border) / <alpha-value>)",
          neon: "rgb(var(--ui-neon) / <alpha-value>)",
          violet: "rgb(var(--ui-violet) / <alpha-value>)",
          success: "rgb(var(--ui-success) / <alpha-value>)",
          warning: "rgb(var(--ui-warning) / <alpha-value>)",
          danger: "rgb(var(--ui-danger) / <alpha-value>)"
        }
      },
      backgroundImage: {
        'gradient-radial': 'radial-gradient(var(--tw-gradient-stops))',
        'hero-glow': 'conic-gradient(from 180deg at 50% 50%, #8A2BE222 0deg, #00E5FF22 180deg, #8A2BE222 360deg)',
      },
    },
  },
  plugins: [],
};
export default config;
