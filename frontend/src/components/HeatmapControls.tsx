import { formatDayTime } from '../format';
import type { HeatLayer } from '../types';

const LAYERS: { id: HeatLayer; label: string }[] = [
  { id: 'risk', label: 'Risk' },
  { id: 'wind', label: 'Wind' },
  { id: 'rain', label: 'Rain' },
  { id: 'snow', label: 'Snow' },
];

interface Props {
  status: 'loading' | 'ready' | 'error';
  start: string | null; // time at hour 0
  hours: number;
  hour: number;
  layer: HeatLayer;
  visible: boolean;
  playing: boolean;
  onHour: (hour: number) => void;
  onLayer: (layer: HeatLayer) => void;
  onVisible: (visible: boolean) => void;
  onPlaying: (playing: boolean) => void;
}

export function HeatmapControls(props: Props) {
  const { status, start, hours, hour, layer, visible, playing } = props;
  const moment = start ? new Date(new Date(start).getTime() + hour * 3600 * 1000) : null;
  const disabled = status !== 'ready' || !visible;

  return (
    <div className="heat-controls">
      <div className="heat-top">
        <label className="switch">
          <input type="checkbox" checked={visible} onChange={(e) => props.onVisible(e.target.checked)} />
          Weather heatmap
        </label>
        <div className="segmented compact" role="radiogroup" aria-label="Heatmap layer">
          {LAYERS.map((item) => (
            <button
              type="button"
              key={item.id}
              role="radio"
              aria-checked={layer === item.id}
              className={layer === item.id ? 'on' : ''}
              disabled={disabled}
              onClick={() => props.onLayer(item.id)}
            >
              {item.label}
            </button>
          ))}
        </div>
        <span className="heat-time">
          {status === 'loading' && (
            <>
              <span className="spinner small" aria-hidden /> Loading forecast…
            </>
          )}
          {status === 'error' && 'Heatmap unavailable'}
          {status === 'ready' && moment && (
            <>
              <strong>+{Math.round(hour)} h</strong> {formatDayTime(moment)}
            </>
          )}
        </span>
      </div>
      <div className="heat-bottom">
        <button
          type="button"
          className="play"
          disabled={disabled}
          onClick={() => props.onPlaying(!playing)}
          aria-label={playing ? 'Pause forecast playback' : 'Play forecast'}
        >
          {playing ? '❚❚' : '▶'}
        </button>
        <span className="tick">0 h</span>
        <input
          type="range"
          min={0}
          max={hours}
          step={0.25}
          value={hour}
          disabled={disabled}
          aria-label="Hours after departure"
          onChange={(e) => {
            props.onPlaying(false);
            props.onHour(Number(e.target.value));
          }}
        />
        <span className="tick">{hours} h</span>
      </div>
    </div>
  );
}
