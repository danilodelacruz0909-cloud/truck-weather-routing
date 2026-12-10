import type { Heatmap, Place, Plan, TripInput } from './types';

async function request<T>(url: string, init?: RequestInit): Promise<T> {
  let response: Response;
  try {
    response = await fetch(url, init);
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

function post<T>(url: string, trip: TripInput, signal: AbortSignal): Promise<T> {
  return request<T>(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(trip),
    signal,
  });
}

export const fetchPlan = (trip: TripInput, signal: AbortSignal) => post<Plan>('/api/plan', trip, signal);

export const fetchHeatmap = (trip: TripInput, signal: AbortSignal) =>
  post<Heatmap>('/api/heatmap', trip, signal);

export async function searchPlaces(query: string, signal: AbortSignal): Promise<Place[]> {
  const data = await request<{ results: Place[] }>(`/api/geocode?q=${encodeURIComponent(query)}`, { signal });
  return data.results;
}
