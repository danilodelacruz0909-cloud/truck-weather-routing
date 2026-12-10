import type { Level } from './types';

export const LEVELS: Level[] = ['low', 'moderate', 'high', 'severe', 'no_travel'];

export const LEVEL_LABEL: Record<Level, string> = {
  low: 'Low',
  moderate: 'Moderate',
  high: 'High',
  severe: 'Severe',
  no_travel: 'No Travel',
  unknown: 'No forecast',
};

export const LEVEL_COLOR: Record<Level, string> = {
  low: '#2e9e5b',
  moderate: '#e0b000',
  high: '#f07f1b',
  severe: '#d7263d',
  no_travel: '#7b1fa2',
  unknown: '#8a94a0',
};
