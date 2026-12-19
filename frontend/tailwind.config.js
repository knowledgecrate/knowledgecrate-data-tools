/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{ts,tsx}"],
  theme: {
    extend: {
      fontFamily: {
        sans: ['"Inter Variable"', "system-ui", "sans-serif"],
        display: ['"Space Grotesk Variable"', '"Inter Variable"', "system-ui", "sans-serif"],
        mono: ["ui-monospace", "SFMono-Regular", "Menlo", "monospace"],
      },
      colors: {
        ink: { 950: "#06060b", 900: "#0b0b14", 800: "#12121f", 700: "#1b1b2d" },
        mute: "#9494a0", // small secondary text: at least 4.5:1 on every surface (WCAG AA); zinc-500 is not
        // accent colours come from CSS variables so admins can switch theme presets at runtime (index.css)
        neon: {
          pink: "rgb(var(--kc-pink) / <alpha-value>)",
          violet: "rgb(var(--kc-violet) / <alpha-value>)",
          cyan: "rgb(var(--kc-cyan) / <alpha-value>)",
          lime: "rgb(var(--kc-lime) / <alpha-value>)",
        },
      },
      backgroundImage: {
        "kc-gradient": "linear-gradient(120deg,rgb(var(--kc-pink)) 0%,rgb(var(--kc-violet)) 40%,rgb(var(--kc-cyan)) 100%)",
      },
      keyframes: {
        float: { "0%,100%": { transform: "translateY(0)" }, "50%": { transform: "translateY(-8px)" } },
        shimmer: { "0%": { backgroundPosition: "0% 50%" }, "100%": { backgroundPosition: "200% 50%" } },
      },
      animation: { float: "float 6s ease-in-out infinite", shimmer: "shimmer 6s linear infinite" },
    },
  },
  plugins: [],
};
