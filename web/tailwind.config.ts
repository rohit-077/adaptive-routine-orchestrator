import type { Config } from "tailwindcss";

// Sunlit Cream — the ARO brand palette.
// cream: ivory base + surface tones
// brand: terracotta — primary accent (links, CTAs, focus)
// sage:  olive — secondary accent (positive states, "reset")
// cocoa: warm near-black — text scale
// taupe: muted warm — secondary text, borders, decorative
const palette = {
  cream: {
    50: "#fffdf7",
    100: "#fef9ef",
    200: "#faf1de",
    300: "#f0e3c5",
    400: "#e6d3a8",
  },
  brand: {
    50: "#fdf2eb",
    100: "#f9dcc7",
    200: "#f3bf9b",
    300: "#ec9d6a",
    500: "#c2562a",
    600: "#a8451f",
    700: "#8a3618",
    800: "#6b290f",
    900: "#4a1d0c",
  },
  sage: {
    50: "#f1f4ec",
    100: "#dde4d2",
    200: "#c2cfb0",
    300: "#a3b58c",
    500: "#6b7e5a",
    700: "#4f6042",
    900: "#2e3826",
  },
  cocoa: {
    50: "#f4efea",
    100: "#e6dcd1",
    200: "#d6c8bd",
    400: "#9a7e6c",
    500: "#6d5547",
    700: "#4a3429",
    800: "#3a2620",
    900: "#3a2620", // softened from #2a1f1a — reads as warm dark brown, not black
  },
  taupe: {
    50: "#f6f0e8",
    100: "#ebe1d5",
    200: "#dcc9b5",
    300: "#cab8a3",
    500: "#b08968",
    700: "#846649",
  },
};

const config: Config = {
  content: ["./app/**/*.{ts,tsx}", "./components/**/*.{ts,tsx}", "./lib/**/*.{ts,tsx}"],
  theme: {
    extend: {
      colors: palette,
      fontFamily: {
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "Consolas", "monospace"],
      },
    },
  },
  plugins: [],
};

export default config;
