import { useCallback, useEffect, useRef, useState } from 'react';
import { fetchHeatmap, fetchPlan, watchWeatherWait } from './api';
import { HeatmapControls } from './components/HeatmapControls';
import { Legend } from './components/Legend';
import { type CheckpointFocus, MapView } from './components/MapView';
import { Sidebar } from './components/Sidebar';
import type { HeatLayer, Heatmap, Plan, TripInput } from './types';

const PLAYBACK_HOURS_PER_SECOND = 5;
const FORECAST_HOURS = 48;

export function App() {
  const [plan, setPlan] = useState<Plan | null>(null);
  const [heatmap, setHeatmap] = useState<Heatmap | null>(null);
  const [heatStatus, setHeatStatus] = useState<'loading' | 'ready' | 'error'>('loading');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [focus, setFocus] = useState<CheckpointFocus | null>(null);
  const [hour, setHour] = useState(0);
  const [layer, setLayer] = useState<HeatLayer>('risk');
  const [heatVisible, setHeatVisible] = useState(true);
  const [playing, setPlaying] = useState(false);
  const pending = useRef<AbortController | null>(null);
  const [weatherWait, setWeatherWait] = useState(false);

  useEffect(() => watchWeatherWait(setWeatherWait), []);

  const submit = useCallback(async (trip: TripInput) => {
    pending.current?.abort();
    const controller = new AbortController();
    pending.current = controller;
    setBusy(true);
    setError(null);
    setPlaying(false);
    try {
      const nextPlan = await fetchPlan(trip, controller.signal);
      setPlan(nextPlan);
      setSelectedId(nextPlan.recommended_id);
      setFocus(null);
      setHour(0);
      setHeatmap(null);
      setHeatStatus('loading');
      setBusy(false);
      // The heatmap reuses the routes the server has just cached, so it loads second.
      try {
        setHeatmap(await fetchHeatmap(trip, controller.signal));
        setHeatStatus('ready');
      } catch (heatError) {
        if ((heatError as Error).name !== 'AbortError') setHeatStatus('error');
      }
    } catch (planError) {
      if ((planError as Error).name === 'AbortError') return;
      setError((planError as Error).message);
      setBusy(false);
    }
  }, []);

  // Forecast playback: advance the hour smoothly and loop at the end.
  useEffect(() => {
    if (!playing) return;
    let frame = 0;
    let last = performance.now();
    const tick = (now: number) => {
      const elapsed = (now - last) / 1000;
      last = now;
      setHour((h) => {
        const next = h + elapsed * PLAYBACK_HOURS_PER_SECOND;
        return next > FORECAST_HOURS ? 0 : next;
      });
      frame = requestAnimationFrame(tick);
    };
    frame = requestAnimationFrame(tick);
    return () => cancelAnimationFrame(frame);
  }, [playing]);

  const selectRoute = useCallback((id: string) => {
    setSelectedId(id);
    setFocus(null);
  }, []);
  const focusCheckpoint = useCallback((index: number) => setFocus({ index, nonce: Date.now() }), []);

  return (
    <div className="app">
      <Sidebar
        plan={plan}
        busy={busy}
        error={error}
        selectedId={selectedId}
        onSubmit={submit}
        onSelect={selectRoute}
        onFocusCheckpoint={focusCheckpoint}
      />

      <main className="map-area">
        <MapView
          plan={plan}
          heatmap={heatmap}
          selectedId={selectedId}
          hour={hour}
          layer={layer}
          heatVisible={heatVisible}
          focus={focus}
          onSelect={selectRoute}
        />
        <Legend />
        {(busy || weatherWait) && (
          <div className="map-status" role="status">
            <span className="spinner small" aria-hidden />{' '}
            {weatherWait
              ? 'The weather provider is busy. Retrying in a few seconds…'
              : 'Finding routes and checking the forecast…'}
          </div>
        )}
        {plan && (
          <HeatmapControls
            status={heatStatus}
            start={heatmap?.start ?? null}
            hours={FORECAST_HOURS}
            hour={hour}
            layer={layer}
            visible={heatVisible}
            playing={playing}
            onHour={setHour}
            onLayer={setLayer}
            onVisible={(visible) => {
              setHeatVisible(visible);
              if (!visible) setPlaying(false);
            }}
            onPlaying={setPlaying}
          />
        )}
      </main>
    </div>
  );
}
