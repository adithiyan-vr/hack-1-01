import type { Config } from 'tailwindcss';

const config: Config = {
  content: ['./index.html', './src/**/*.{ts,tsx}'],
  theme: {
    extend: {
      colors: {
        cream: {
          DEFAULT: 'var(--color-cream)',
          deep: 'var(--color-cream-deep)',
        },
        surface: {
          DEFAULT: 'var(--color-surface)',
          soft: 'var(--color-surface-soft)',
        },
        forest: {
          DEFAULT: 'var(--color-forest)',
          hover: 'var(--color-forest-hover)',
          soft: 'var(--color-forest-soft)',
        },
        accent: {
          DEFAULT: 'var(--color-accent)',
          hover: 'var(--color-accent-hover)',
        },
        ink: 'var(--color-text)',
        muted: 'var(--color-muted)',
        border: {
          DEFAULT: 'var(--color-border)',
          strong: 'var(--color-border-strong)',
        },
        pastel: {
          mint: 'var(--color-pastel-mint)',
          'mint-border': 'var(--color-pastel-mint-border)',
          'mint-text': 'var(--color-pastel-mint-text)',
          sand: 'var(--color-pastel-sand)',
          'sand-border': 'var(--color-pastel-sand-border)',
          'sand-text': 'var(--color-pastel-sand-text)',
          rose: 'var(--color-pastel-rose)',
          'rose-border': 'var(--color-pastel-rose-border)',
          'rose-text': 'var(--color-pastel-rose-text)',
          sky: 'var(--color-pastel-sky)',
          'sky-border': 'var(--color-pastel-sky-border)',
          'sky-text': 'var(--color-pastel-sky-text)',
          lavender: 'var(--color-pastel-lavender)',
          'lavender-border': 'var(--color-pastel-lavender-border)',
          'lavender-text': 'var(--color-pastel-lavender-text)',
        },
        positive: 'var(--color-positive)',
        warning: 'var(--color-warning)',
        danger: 'var(--color-danger)',
        info: 'var(--color-info)',
      },
      fontFamily: {
        display: ['var(--font-display)'],
        serif: ['var(--font-serif)'],
        sans: ['var(--font-sans)'],
      },
      borderRadius: {
        card: 'var(--radius-card)',
      },
      boxShadow: {
        card: 'var(--shadow-card)',
        elevated: 'var(--shadow-elevated)',
      },
    },
  },
  plugins: [],
};

export default config;
