/** @type {import('tailwindcss').Config} */
export default {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  darkMode: 'class',
  theme: {
    extend: {
      fontFamily: { sans: ['"Inter Variable"', 'system-ui', 'sans-serif'] },
      colors: {
        canvas: 'rgb(var(--canvas) / <alpha-value>)',
        surface: 'rgb(var(--surface) / <alpha-value>)',
        line: 'rgb(var(--line) / <alpha-value>)',
        ink: 'rgb(var(--ink) / <alpha-value>)',
        muted: 'rgb(var(--muted) / <alpha-value>)',
        brand: {
          50: '#F1EFFE', 100: '#E4E0FD', 200: '#C9C2FB', 400: '#7D72EA',
          500: '#5B4FE0', 600: '#4B3FD0', 700: '#3D33B0',
        },
        sidebar: { DEFAULT: '#2A2A5C', deep: '#222250', hover: '#35356B' },
        tile: {
          lavender: 'rgb(var(--tile-lavender) / <alpha-value>)',
          mint: 'rgb(var(--tile-mint) / <alpha-value>)',
          peach: 'rgb(var(--tile-peach) / <alpha-value>)',
          sky: 'rgb(var(--tile-sky) / <alpha-value>)',
        },
      },
      borderRadius: { xl: '14px', '2xl': '18px' },
      boxShadow: { card: '0 1px 2px rgb(16 24 40 / 0.04), 0 4px 16px -4px rgb(16 24 40 / 0.06)' },
    },
  },
  plugins: [],
}
