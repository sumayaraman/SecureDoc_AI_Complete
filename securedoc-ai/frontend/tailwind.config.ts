import type { Config } from 'tailwindcss';

const config: Config = {
  content: ['./app/**/*.{ts,tsx}', './components/**/*.{ts,tsx}', './lib/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        void: '#000000',
        ink: '#ffffff',
        body: '#d1fae5',
        mint: '#a7f3d0',
        muted: 'rgba(110, 231, 183, 0.72)',
        brand: '#22c55e',
        'brand-bright': '#4ade80',
        surface: '#052e16',
        'surface-alt': '#064e3b',
        field: '#022c22',
      },
      boxShadow: {
        soft: '0 0 20px rgba(34, 197, 94, 0.14)',
        glow: '0 0 24px rgba(34, 197, 94, 0.24)',
      },
    },
  },
  plugins: [],
};

export default config;
