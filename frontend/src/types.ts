export type Level = 'low' | 'moderate' | 'high' | 'severe' | 'no_travel' | 'unknown';
export type HeatLayer = 'risk' | 'wind' | 'rain' | 'snow';
export type LonLat = [number, number];

export interface Place {
  label: string;
  lat: number;
  lon: number;
}

export interface Checkpoint {
  index: number;
  mile: number;
  from_mi: number;
  to_mi: number;
  lat: number;
  lon: number;
  eta: string;
  level: Level;
  weather: {
    wind_mph: number;
    gust_mph: number | null;
    rain_in_hr: number;
    snow_in_hr: number;
    temp_f: number | null;
  } | null;
  detail: {
    wind: Level;
    rain: Level;
    snow: Level;
    drivers: string[];
    load_rule: string | null;
  } | null;
}

export interface RouteSegment {
  level: Level;
  from_mi: number;
  to_mi: number;
  coords: LonLat[];
}

export interface Route {
  id: string;
  name: string;
  rank: number;
  distance_mi: number;
  duration_s: number;
  arrival: string;
  summary: {
    miles: Record<Level, number>;
    average_risk: number | null;
    worst_level: Level;
  };
  checkpoints: Checkpoint[];
  segments: RouteSegment[];
  timeline: { step_min: number; positions: LonLat[] };
}

export interface Plan {
  departure: string;
  load_lb: number;
  interval_mi: number;
  recommended_id: string;
  recommendation_reason: string;
  notices: string[];
  routes: Route[];
}

export interface Heatmap {
  grid: {
    south: number;
    west: number;
    step_lat: number;
    step_lon: number;
    rows: number;
    cols: number;
    nodes: number[];
  };
  start: string;
  hours: number;
  scale: number;
  layers: Record<HeatLayer, number[][]>;
}

export interface TripInput {
  origin: Place;
  destination: Place;
  departure: string;
  load_lb: number;
  interval_mi: number;
}
