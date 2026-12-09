/**
 * Reads CSS custom properties defined in src/styles/tokens.css so chart libraries
 * (e.g. Recharts) never need hard-coded colour hex values in TypeScript files.
 */
export function readTokenColor(varName: string, fallbackVar = ''): string {
  if (typeof window === 'undefined' || typeof document === 'undefined') {
    return fallbackVar;
  }
  const value = getComputedStyle(document.documentElement).getPropertyValue(varName).trim();
  return value || fallbackVar;
}

export function getChartPalette() {
  return {
    forest: readTokenColor('--color-forest'),
    accent: readTokenColor('--color-accent'),
    mint: readTokenColor('--color-pastel-mint'),
    mintText: readTokenColor('--color-pastel-mint-text'),
    sand: readTokenColor('--color-pastel-sand'),
    sandText: readTokenColor('--color-pastel-sand-text'),
    rose: readTokenColor('--color-pastel-rose'),
    roseText: readTokenColor('--color-pastel-rose-text'),
    sky: readTokenColor('--color-pastel-sky'),
    skyText: readTokenColor('--color-pastel-sky-text'),
    lavender: readTokenColor('--color-pastel-lavender'),
    lavenderText: readTokenColor('--color-pastel-lavender-text'),
    muted: readTokenColor('--color-muted'),
    border: readTokenColor('--color-border'),
    surface: readTokenColor('--color-surface'),
    ink: readTokenColor('--color-text'),
    positive: readTokenColor('--color-positive'),
    danger: readTokenColor('--color-danger'),
  };
}
