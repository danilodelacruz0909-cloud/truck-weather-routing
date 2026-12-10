import { memo, useMemo } from 'react';
import { timeZoneName } from '../format';
import type { Plan, TripInput } from '../types';
import { CheckpointTable } from './CheckpointTable';
import { AlertIcon, GithubIcon, InfoIcon, LogoMark, RouteIcon, ShieldCheckIcon, WindIcon } from './icons';
import { RiskRules } from './Legend';
import { RouteCard } from './RouteCard';
import { RouteProfile } from './RouteProfile';
import { TripForm } from './TripForm';

const REPOSITORY_URL = 'https://github.com/danilodelacruz0909-cloud/truck-weather-routing';

interface Props {
  plan: Plan | null;
  busy: boolean;
  error: string | null;
  selectedId: string | null;
  onSubmit: (trip: TripInput) => void;
  onSelect: (routeId: string) => void;
  onFocusCheckpoint: (index: number) => void;
}

function Intro() {
  return (
    <ul className="intro">
      <li>
        <span><RouteIcon size={18} /></span>
        <div>
          <strong>Three route options</strong>
          <p>Compared side by side with distance, drive time and arrival.</p>
        </div>
      </li>
      <li>
        <span><WindIcon size={18} /></span>
        <div>
          <strong>Weather when the truck gets there</strong>
          <p>Each checkpoint uses the forecast for its own arrival time.</p>
        </div>
      </li>
      <li>
        <span><ShieldCheckIcon size={18} /></span>
        <div>
          <strong>Risk for your load</strong>
          <p>Wind limits tighten for heavier loads, and the safest route is recommended.</p>
        </div>
      </li>
    </ul>
  );
}

function LoadingCards() {
  return (
    <div className="route-list" aria-busy aria-label="Loading routes">
      {[0, 1, 2].map((i) => (
        <div className="route-card skeleton" key={i}>
          <div className="bone w40" />
          <div className="bone w70" />
          <div className="bone bar" />
          <div className="bone w55" />
        </div>
      ))}
    </div>
  );
}

/** Memoised so forecast playback, which updates 60 times a second, never re-renders it. */
export const Sidebar = memo(function Sidebar(props: Props) {
  const { plan, busy, error, selectedId, onSubmit, onSelect, onFocusCheckpoint } = props;
  const ranked = useMemo(() => (plan ? [...plan.routes].sort((a, b) => a.rank - b.rank) : []), [plan]);
  const fastest = useMemo(() => Math.min(...(plan?.routes.map((r) => r.duration_s) ?? [0])), [plan]);
  const selected = plan?.routes.find((route) => route.id === selectedId) ?? null;
  const zone = useMemo(timeZoneName, []);

  return (
    <aside className="sidebar">
      <header className="brand">
        <span className="brand-mark">
          <LogoMark />
        </span>
        <div>
          <h1>Weather-Aware Truck Routing</h1>
          <p>The safest route for your load and the weather ahead</p>
        </div>
        <a href={REPOSITORY_URL} target="_blank" rel="noreferrer" title="View the source on GitHub" aria-label="View the source on GitHub">
          <GithubIcon size={18} />
        </a>
      </header>

      <div className="sidebar-body">
        <TripForm busy={busy} onSubmit={onSubmit} />

        {error && (
          <div className="alert error" role="alert">
            <AlertIcon /> <span>{error}</span>
          </div>
        )}

        {busy && !plan && <LoadingCards />}

        {plan && (
          <div className={`results${busy ? ' stale' : ''}`}>
            {plan.notices.map((notice) => (
              <div className="alert notice" key={notice}>
                <InfoIcon /> <span>{notice}</span>
              </div>
            ))}

            <section className="recommendation">
              <span className="recommendation-icon">
                <ShieldCheckIcon size={20} />
              </span>
              <div>
                <h2>Route {plan.recommended_id} is recommended</h2>
                <p>{plan.recommendation_reason}</p>
              </div>
            </section>

            <h2 className="section-title">
              Routes <span>ranked by safety, then time</span>
            </h2>
            <div className="route-list">
              {ranked.map((route) => (
                <RouteCard
                  key={route.id}
                  route={route}
                  recommended={route.id === plan.recommended_id}
                  selected={route.id === selectedId}
                  fastestSeconds={fastest}
                  onSelect={onSelect}
                />
              ))}
            </div>

            {selected && <RouteProfile route={selected} onFocus={onFocusCheckpoint} />}
            {selected && <CheckpointTable route={selected} onFocus={onFocusCheckpoint} />}
            <p className="caption">
              Times are shown in {zone}. Weather is sampled every {plan.interval_mi} miles for a load of{' '}
              {plan.load_lb.toLocaleString()} lb.
            </p>
          </div>
        )}

        {!plan && !busy && !error && <Intro />}

        <RiskRules />
        <p className="credits">
          Routing by OSRM · Weather by Open-Meteo · Places by Photon · Map © OpenStreetMap, OpenFreeMap
        </p>
      </div>
    </aside>
  );
});
