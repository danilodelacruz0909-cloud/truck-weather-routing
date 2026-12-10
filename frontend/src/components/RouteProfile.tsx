import { memo } from 'react';
import { formatDayTime, formatMiles } from '../format';
import { LEVEL_COLOR, LEVEL_LABEL, WIND_STEPS } from '../risk';
import type { Route } from '../types';

interface Props {
  route: Route;
  onFocus: (index: number) => void;
}

/**
 * Wind speed at every checkpoint along the route, coloured by the checkpoint's
 * overall risk. Shows at a glance where on the trip the weather gets worse.
 */
export const RouteProfile = memo(function RouteProfile({ route, onFocus }: Props) {
  const winds = route.checkpoints.map((cp) => cp.weather?.wind_mph ?? 0);
  const top = Math.max(40, Math.ceil((Math.max(...winds) + 5) / 10) * 10);
  const first = route.checkpoints[0];
  const last = route.checkpoints[route.checkpoints.length - 1];

  return (
    <section className="profile">
      <h3 className="section-title">
        Weather along {route.name}
        <span>wind at arrival, mph</span>
      </h3>
      <div className="profile-chart">
        {WIND_STEPS.filter((step) => step < top).map((step) => (
          <div className="profile-step" key={step} style={{ bottom: `${(step / top) * 100}%` }}>
            <span>{step}</span>
          </div>
        ))}
        <div className="profile-bars">
          {route.checkpoints.map((cp) => {
            const w = cp.weather;
            const wet = w && (w.rain_in_hr >= 0.01 || w.snow_in_hr >= 0.05);
            const label = w
              ? `Mile ${Math.round(cp.mile)} · ${formatDayTime(cp.eta)} · wind ${Math.round(w.wind_mph)} mph` +
                (w.rain_in_hr >= 0.01 ? ` · rain ${w.rain_in_hr.toFixed(2)} in/hr` : '') +
                (w.snow_in_hr >= 0.05 ? ` · snow ${w.snow_in_hr.toFixed(1)} in/hr` : '') +
                ` · ${LEVEL_LABEL[cp.level]}`
              : `Mile ${Math.round(cp.mile)} · no forecast`;
            return (
              <button type="button" key={cp.index} title={label} aria-label={label} onClick={() => onFocus(cp.index)}>
                {wet && <i className={w.snow_in_hr >= 0.05 ? 'snow' : 'rain'} />}
                <span
                  className={w ? '' : 'unknown'}
                  style={{
                    height: w ? `${Math.max(4, (w.wind_mph / top) * 100)}%` : '18%',
                    background: w ? LEVEL_COLOR[cp.level] : undefined,
                  }}
                />
              </button>
            );
          })}
        </div>
      </div>
      <div className="profile-axis">
        <span>
          Start · {formatDayTime(first.eta)}
        </span>
        <span>
          {formatMiles(route.distance_mi)} · {formatDayTime(last.eta)}
        </span>
      </div>
      <p className="caption">
        Bar colour is the checkpoint's risk level. A dot marks rain or snow. Select a bar to see it on the map.
      </p>
    </section>
  );
});
