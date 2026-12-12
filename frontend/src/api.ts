import type { Heatmap, Place, Plan, TripInput } from './types';

// An absolute API origin is required when the frontend runs on GitHub Pages.
// Keep relative /api URLs for the existing combined Django deployment and local dev.
const API_ORIGIN = (import.meta.env.VITE_API_BASE_URL || '').replace(/\/$/, '');

function apiUrl(path: string): string {
  return `${API_ORIGIN}${path}`;
}

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(apiUrl(url), init);
  } catch (error) {
    if ((error as Error).name === 'AbortError') throw error;
    throw new Error('Cannot reach the server. Check your connection and try again.');
  }
  const body = await response.json().catch(() => null);
  if (!response.ok) {
    throw new Error(body?.error ?? `The server returned an error (${response.status}).`);
  }
  return body as T;
}

/** Sent by the server when its weather provider is rate limiting it. */
interface WeatherRequest {
  url: string;
  params: Record<string, string>;
  points: [number, number][];
  batch_size: number;
}

// Identifies the forecasts this tab relays, so they are only used for its own requests.
const relayId = crypto.randomUUID();
const MAX_RELAY_ROUNDS = 3;

// The provider also limits requests per minute. That limit clears quickly, so wait it out.
const MINUTE_LIMIT_WAITS_MS = [8_000, 15_000, 20_000, 25_000];

function sleep(ms: number, signal: AbortSignal): Promise<void> {
  return new Promise((resolve, reject) => {
    const abort = () => {
      clearTimeout(timer);
      reject(new DOMException('Aborted', 'AbortError'));
    };
    const timer = setTimeout(() => {
      signal.removeEventListener('abort', abort);
      resolve();
    }, ms);
    signal.addEventListener('abort', abort, { once: true });
  });
}

/** Called with true while a request is paused for the provider's per-minute limit. */
let onWeatherWait: (waiting: boolean) => void = () => {};
export function watchWeatherWait(listener: (waiting: boolean) => void): () => void {
  onWeatherWait = listener;
  return () => {
    onWeatherWait = () => {};
  };
}

async function fetchForecast(url: string, signal: AbortSignal): Promise<unknown> {
  for (let attempt = 0; ; attempt += 1) {
    let response: Response;
    try {
      response = await fetch(url, { signal });
    } catch (error) {
      if ((error as Error).name === 'AbortError') throw error;
      throw new Error('Cannot reach the weather provider. Check your connection and try again.');
    }
    const data = await response.json().catch(() => null);
    if (response.ok && data) return data;
    const reason: string = data?.reason ?? `status ${response.status}`;
    const minuteLimit = response.status === 429 && !/daily|hourly/i.test(reason);
    if (!minuteLimit || attempt >= MINUTE_LIMIT_WAITS_MS.length) {
      throw new Error(`Weather provider error: ${reason.replace(/\.$/, '')}.`);
    }
    onWeatherWait(true);
    try {
      await sleep(MINUTE_LIMIT_WAITS_MS[attempt], signal);
    } finally {
      onWeatherWait(false);
    }
  }
}

/**
 * Fetch the forecasts the server could not get and hand them to it.
 *
 * The free weather tier is limited per IP address and hosting platforms share
 * addresses, so the server can be refused while this browser is not. The
 * server still does all the risk work: this only relays raw provider data.
 */
async function relayWeather(needed: WeatherRequest, signal: AbortSignal): Promise<void> {
  const { start_date, end_date } = needed.params;
  for (let i = 0; i < needed.points.length; i += needed.batch_size) {
    const points = needed.points.slice(i, i + needed.batch_size);
    const query = new URLSearchParams({
      ...needed.params,
      latitude: points.map(([lat]) => lat.toFixed(2)).join(','),
      longitude: points.map(([, lon]) => lon.toFixed(2)).join(','),
    });
    const data = await fetchForecast(`${needed.url}?${query}`, signal);
    const entries = (Array.isArray(data) ? data : [data]) as { hourly: unknown }[];
    await request('/api/weather', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({
        relay_id: relayId,
        start_date,
        end_date,
        points,
        results: entries.map((entry) => entry.hourly),
      }),
      signal,
    });
  }
}

async function post<T>(url: string, trip: TripInput, signal: AbortSignal): Promise<T> {
  for (let round = 0; ; round += 1) {
    const body = await request<T & { weather_needed?: WeatherRequest; error?: string }>(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ ...trip, relay_id: relayId }),
      signal,
    });
    if (!body.weather_needed) return body;
    if (round >= MAX_RELAY_ROUNDS) throw new Error(body.error ?? 'Weather is unavailable right now.');
    await relayWeather(body.weather_needed, signal);
  }
}

export const fetchPlan = (trip: TripInput, signal: AbortSignal) => post<Plan>('/api/plan', trip, signal);

export const fetchHeatmap = (trip: TripInput, signal: AbortSignal) =>
  post<Heatmap>('/api/heatmap', trip, signal);

export async function searchPlaces(query: string, signal: AbortSignal): Promise<Place[]> {
  const data = await request<{ results: Place[] }>(`/api/geocode?q=${encodeURIComponent(query)}`, { signal });
  return data.results;
}
