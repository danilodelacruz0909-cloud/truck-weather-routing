import { memo } from 'react';
import { formatDateTime, formatDuration, formatMiles } from '../format';
import { LEVELS, LEVEL_COLOR, LEVEL_LABEL } from '../risk';
import type { Level, Route } from '../types';

interface Props {
  route: Route;
  recommended: boolean;
  selected: boolean;
  fastestSeconds: number;
  onSelect: (id: string) => void;
}

const SHOWN: Level[] = [...LEVELS, 'unknown'];

export const RouteCard = memo(function RouteCard({ route, recommended, selected, fastestSeconds, onSelect }: Props) {
  const { miles, average_risk, worst_level } = route.summary;
  const total = SHOWN.reduce((sum, level) => sum + miles[level], 0) || 1;
  const present = SHOWN.filter((level) => miles[level] >= 0.5);
  const extraSeconds = route.duration_s - fastestSeconds;

  return (
    <button
      type="button"
      className={`route-card${selected ? ' selected' : ''}${recommended ? ' recommended' : ''}`}
      aria-pressed={selected}
      onClick={() => onSelect(route.id)}
    >
      <div className="route-head">
        <span className="route-letter">{route.id}</span>
        <div className="route-title">
          <span className="route-name">
            {route.name}
            {recommended && <span className="badge good">Recommended</span>}
            {miles.no_travel > 0 && <span className="badge blocked">No Travel</span>}
          </span>
          <span className="route-sub">
            {formatMiles(route.distance_mi)} · arrives {formatDateTime(route.arrival)}
          </span>
        </div>
        <div className="route-time">
          <strong>{formatDuration(route.duration_s)}</strong>
          <span className={extraSeconds < 60 ? 'fastest' : ''}>
            {extraSeconds < 60 ? 'Fastest' : `+${formatDuration(extraSeconds)}`}
          </span>
        </div>
      </div>

      <div className="risk-bar" role="img" aria-label="Share of the route at each risk level">
        {present.map((level) => (
          <span key={level} style={{ width: `${(miles[level] / total) * 100}%`, background: LEVEL_COLOR[level] }} />
        ))}
      </div>

      <div className="risk-miles">
        {present.map((level) => (
          <span key={level}>
            <i style={{ background: LEVEL_COLOR[level] }} />
            {LEVEL_LABEL[level]} <b>{formatMiles(miles[level])}</b>
          </span>
        ))}
      </div>

      <dl className="route-stats">
        <div>
          <dt>Worst level</dt>
          <dd style={{ color: LEVEL_COLOR[worst_level] }}>{LEVEL_LABEL[worst_level]}</dd>
        </div>
        <div>
          <dt>Severe</dt>
          <dd>{formatMiles(miles.severe)}</dd>
        </div>
        <div>
          <dt>High</dt>
          <dd>{formatMiles(miles.high)}</dd>
        </div>
        <div>
          <dt title="Mile-weighted average on a scale from 0 (Low) to 4 (No Travel)">Avg risk</dt>
          <dd>{average_risk === null ? '–' : average_risk.toFixed(2)}</dd>
        </div>
      </dl>
    </button>
  );
});
