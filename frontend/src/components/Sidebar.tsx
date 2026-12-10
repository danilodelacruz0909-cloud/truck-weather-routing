import { memo, useMemo } from 'react';
import { timeZoneName } from '../format';
import type { Plan, TripInput } from '../types';
import { CheckpointTable } from './CheckpointTable';
import { RiskRules } from './Legend';
import { RouteCard } from './RouteCard';
import { TripForm } from './TripForm';

interface Props {
  plan: Plan | null;
  busy: boolean;
  error: string | null;
  selectedId: string | null;
  onSubmit: (trip: TripInput) => void;
  onSelect: (routeId: string) => void;
  onFocusCheckpoint: (index: number) => void;
}

/** Memoised so forecast playback, which updates 60 times a second, never re-renders it. */
export const Sidebar = memo(function Sidebar(props: Props) {
  const { plan, busy, error, selectedId, onSubmit, onSelect, onFocusCheckpoint } = props;
  const ranked = useMemo(() => (plan ? [...plan.routes].sort((a, b) => a.rank - b.rank) : []), [plan]);
  const selected = plan?.routes.find((route) => route.id === selectedId) ?? null;
  const zone = useMemo(timeZoneName, []);

  return (
    <aside className="sidebar">
      <header>
        <h1>Weather-Aware Truck Routing</h1>
        <p>Compare routes by the weather the truck will meet on the way.</p>
      </header>

      <TripForm busy={busy} onSubmit={onSubmit} />

      {error && (
        <div className="alert error" role="alert">
          {error}
        </div>
      )}

      {plan && (
        <div className="results">
          {plan.notices.map((notice) => (
            <div className="alert notice" key={notice}>
              {notice}
            </div>
          ))}

          <section className="recommendation">
            <h2>Recommended: Route {plan.recommended_id}</h2>
            <p>{plan.recommendation_reason}</p>
          </section>

          <div className="route-list">
            {ranked.map((route) => (
              <RouteCard
                key={route.id}
                route={route}
                recommended={route.id === plan.recommended_id}
                selected={route.id === selectedId}
                onSelect={onSelect}
              />
            ))}
          </div>

          {selected && <CheckpointTable route={selected} onFocus={onFocusCheckpoint} />}
          <p className="footnote">
            Times are shown in {zone}. Weather is sampled every {plan.interval_mi} miles for a load of{' '}
            {plan.load_lb.toLocaleString()} lb.
          </p>
        </div>
      )}

      {!plan && !busy && !error && (
        <p className="hint">
          Enter a trip to see three route options, the forecast at each checkpoint when the truck gets there,
          and the route recommended for your load.
        </p>
      )}

      <RiskRules />
      <p className="credits">
        Routing by OSRM · Weather by Open-Meteo · Places by Photon · Map © OpenStreetMap, OpenFreeMap
      </p>
    </aside>
  );
});
