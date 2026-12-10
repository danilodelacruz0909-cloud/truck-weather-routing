import { formatDayTime } from '../format';
import { LAYER_SCALE } from '../risk';
import type { HeatLayer } from '../types';
import { PauseIcon, PlayIcon } from './icons';

const LAYERS: { id: HeatLayer; label: string }[] = [
  { id: 'risk', label: 'Risk' },
  { id: 'wind', label: 'Wind' },
  { id: 'rain', label: 'Rain' },
  { id: 'snow', label: 'Snow' },
];
const TICK_HOURS = [0, 12, 24, 36, 48];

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
  const scale = LAYER_SCALE[layer];

  return (
    <div className={`heat-controls${disabled ? ' off' : ''}`}>
      <div className="heat-top">
        <label className="switch">
          <input type="checkbox" checked={visible} onChange={(e) => props.onVisible(e.target.checked)} />
          <span className="track" aria-hidden />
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
        <span className="heat-time" aria-live="off">
          {status === 'loading' && (
            <>
              <span className="spinner small" aria-hidden /> Loading forecast…
            </>
          )}
          {status === 'error' && 'Heatmap unavailable'}
          {status === 'ready' && moment && (
            <>
              <strong>+{Math.round(hour)} h</strong>
              <span>{formatDayTime(moment)}</span>
            </>
          )}
        </span>
      </div>

      <div className="heat-slider">
        <button
          type="button"
          className="play"
          disabled={disabled}
          onClick={() => props.onPlaying(!playing)}
          aria-label={playing ? 'Pause forecast playback' : 'Play forecast'}
        >
          {playing ? <PauseIcon /> : <PlayIcon />}
        </button>
        <div className="slider-wrap">
          <input
            type="range"
            min={0}
            max={hours}
            step={0.25}
            value={hour}
            disabled={disabled}
            aria-label="Hours after departure"
            style={{ '--progress': `${(hour / hours) * 100}%` } as React.CSSProperties}
            onChange={(e) => {
              props.onPlaying(false);
              props.onHour(Number(e.target.value));
            }}
          />
          <div className="ticks" aria-hidden>
            {TICK_HOURS.map((tick) => (
              <span key={tick}>{tick === 0 ? 'Departure' : `+${tick} h`}</span>
            ))}
          </div>
        </div>
      </div>

      <div className="heat-scale" aria-label={`${scale.title} scale`}>
        <span className="scale-title">{scale.title}</span>
        <div className="scale-bar">
          {scale.ticks.map((tick) => (
            <span key={tick}>{tick}</span>
          ))}
        </div>
      </div>
    </div>
  );
}
