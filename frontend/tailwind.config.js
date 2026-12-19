/** @type {import('tailwindcss').Config} */
export default {
  content: ["./index.html", "./src/**/*.{js,jsx}"],
  theme: { extend: {
    colors: {
      forest: { 950: "#102d27", 900: "#173f35", 800: "#225447", 700: "#2d6a57", 100: "#e7f0e9" },
      cream: "#f7f6ef",
      sand: "#eeede3",
      coral: "#e77b61"
    },
    fontFamily: { sans: ["DM Sans", "sans-serif"], display: ["Manrope", "sans-serif"] }
  }},
  plugins: []
};
