import { memo } from 'react';
import { formatDayTime } from '../format';
import { LEVEL_COLOR, LEVEL_LABEL } from '../risk';
import type { Route } from '../types';

interface Props {
  route: Route;
  onFocus: (index: number) => void;
}

export const CheckpointTable = memo(function CheckpointTable({ route, onFocus }: Props) {
  return (
    <section className="checkpoints">
      <h3 className="section-title">
        Checkpoints <span>{route.checkpoints.length} on {route.name}</span>
      </h3>
      <div className="table-scroll">
        <table>
          <thead>
            <tr>
              <th>Mile</th>
              <th>ETA</th>
              <th className="num">Wind</th>
              <th className="num">Rain</th>
              <th className="num">Snow</th>
              <th>Risk</th>
            </tr>
          </thead>
          <tbody>
            {route.checkpoints.map((cp) => (
              <tr key={cp.index} onClick={() => onFocus(cp.index)} title="Show on the map">
                <td className="num-left">{Math.round(cp.mile)}</td>
                <td>{formatDayTime(cp.eta)}</td>
                <td className="num">{cp.weather ? Math.round(cp.weather.wind_mph) : '–'}</td>
                <td className="num">{cp.weather ? cp.weather.rain_in_hr.toFixed(2) : '–'}</td>
                <td className="num">{cp.weather ? cp.weather.snow_in_hr.toFixed(1) : '–'}</td>
                <td>
                  <span className="level-pill" style={{ color: LEVEL_COLOR[cp.level] }}>
                    <i style={{ background: LEVEL_COLOR[cp.level] }} />
                    {LEVEL_LABEL[cp.level]}
                  </span>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="caption">Wind in mph, rain and snow in inches per hour, at the truck's arrival time.</p>
    </section>
  );
});
