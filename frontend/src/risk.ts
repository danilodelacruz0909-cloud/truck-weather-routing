import type { HeatLayer, Level } from './types';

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

/** Band edges shown under the heatmap for each layer (same values as the backend rules). */
export const LAYER_SCALE: Record<HeatLayer, { title: string; ticks: string[] }> = {
  risk: { title: 'Overall risk', ticks: ['Low', 'Moderate', 'High', 'Severe', 'No Travel'] },
  wind: { title: 'Wind, mph', ticks: ['< 25', '25', '35', '45', '55 +'] },
  rain: { title: 'Rain, in/hr', ticks: ['< 0.10', '0.10', '0.25', '0.50', '> 1.00'] },
  snow: { title: 'Snow, in/hr', ticks: ['< 0.5', '0.5', '1.0', '2.0', '> 3.0'] },
};

/** Wind speeds (mph) where the risk level steps up, for the route profile chart. */
export const WIND_STEPS = [25, 35, 45, 55];
