import { formatDateTime, formatDuration, formatMiles } from '../format';
import { LEVELS, LEVEL_COLOR, LEVEL_LABEL } from '../risk';
import type { Level, Route } from '../types';

interface Props {
  route: Route;
  recommended: boolean;
  selected: boolean;
  onSelect: (id: string) => void;
}

export function RouteCard({ route, recommended, selected, onSelect }: Props) {
  const { miles, average_risk, worst_level } = route.summary;
  const shown: Level[] = [...LEVELS, 'unknown'];
  const total = shown.reduce((sum, level) => sum + miles[level], 0) || 1;
  const blocked = miles.no_travel > 0;

  return (
    <button
      type="button"
      className={`route-card${selected ? ' selected' : ''}`}
      aria-pressed={selected}
      onClick={() => onSelect(route.id)}
    >
      <div className="route-head">
        <span className="route-letter">{route.id}</span>
        <span className="route-name">{route.name}</span>
        {recommended && <span className="badge recommended">Recommended</span>}
        {blocked && <span className="badge blocked">No Travel conditions</span>}
      </div>

      <div className="route-facts">
        <strong>{formatDuration(route.duration_s)}</strong>
        <span>{formatMiles(route.distance_mi)}</span>
        <span>Arrives {formatDateTime(route.arrival)}</span>
      </div>

      <div className="risk-bar" role="img" aria-label="Share of the route at each risk level">
        {shown.map(
          (level) =>
            miles[level] > 0 && (
              <span
                key={level}
                style={{ width: `${(miles[level] / total) * 100}%`, background: LEVEL_COLOR[level] }}
                title={`${LEVEL_LABEL[level]}: ${formatMiles(miles[level])}`}
              />
            ),
        )}
      </div>

      <dl className="route-stats">
        <div>
          <dt>Worst</dt>
          <dd>
            <span className="dot" style={{ background: LEVEL_COLOR[worst_level] }} />
            {LEVEL_LABEL[worst_level]}
          </dd>
        </div>
        {blocked && (
          <div>
            <dt>No Travel</dt>
            <dd>{formatMiles(miles.no_travel)}</dd>
          </div>
        )}
        <div>
          <dt>Severe</dt>
          <dd>{formatMiles(miles.severe)}</dd>
        </div>
        <div>
          <dt>High</dt>
          <dd>{formatMiles(miles.high)}</dd>
        </div>
        <div>
          <dt>Avg risk</dt>
          <dd title="Mile-weighted average on a scale from 0 (Low) to 4 (No Travel)">
            {average_risk === null ? '–' : average_risk.toFixed(1)}
          </dd>
        </div>
      </dl>
    </button>
  );
}
