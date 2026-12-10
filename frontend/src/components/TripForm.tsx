import { useState } from 'react';
import { toLocalInputValue } from '../format';
import type { Place, TripInput } from '../types';
import { ArrowRightIcon, ClockIcon, InfoIcon, SwapIcon, WeightIcon } from './icons';
import { PlaceInput } from './PlaceInput';

const INTERVALS = [10, 25, 50];

const EXAMPLES: { name: string; origin: Place; destination: Place }[] = [
  {
    name: 'Chicago → Denver',
    origin: { label: 'Chicago, Illinois, United States', lat: 41.87556, lon: -87.62442 },
    destination: { label: 'Denver, Colorado, United States', lat: 39.73924, lon: -104.98486 },
  },
  {
    name: 'Cheyenne → Salt Lake City',
    origin: { label: 'Cheyenne, Wyoming, United States', lat: 41.13998, lon: -104.82025 },
    destination: { label: 'Salt Lake City, Utah, United States', lat: 40.75962, lon: -111.8868 },
  },
  {
    name: 'Buffalo → Boston',
    origin: { label: 'Buffalo, New York, United States', lat: 42.88645, lon: -78.87837 },
    destination: { label: 'Boston, Massachusetts, United States', lat: 42.35543, lon: -71.06051 },
  },
];

function defaultDeparture(): string {
  const date = new Date(Date.now() + 30 * 60 * 1000);
  date.setMinutes(Math.ceil(date.getMinutes() / 15) * 15, 0, 0);
  return toLocalInputValue(date);
}

/** Which of the brief's load rules apply at this weight. */
function loadRuleHint(loadLb: number): string {
  if (loadLb > 40000) return 'Over 40,000 lb: 35–44 mph wind counts as Severe and 45–54 mph as No Travel.';
  if (loadLb > 30000) return 'Over 30,000 lb: 45–54 mph wind counts as No Travel.';
  return 'At this weight the standard wind limits apply.';
}

interface Props {
  busy: boolean;
  onSubmit: (trip: TripInput) => void;
}

export function TripForm({ busy, onSubmit }: Props) {
  const [origin, setOrigin] = useState<Place | null>(null);
  const [destination, setDestination] = useState<Place | null>(null);
  const [departure, setDeparture] = useState(defaultDeparture);
  const [load, setLoad] = useState('42000');
  const [interval, setIntervalMiles] = useState(25);
  const [problem, setProblem] = useState<string | null>(null);

  const loadLb = Number(load);
  const loadValid = load.trim() !== '' && Number.isFinite(loadLb) && loadLb >= 0;

  const submit = (event: React.FormEvent) => {
    event.preventDefault();
    const when = new Date(departure);
    if (!origin || !destination) {
      setProblem('Choose the origin and destination from the suggestions.');
    } else if (Number.isNaN(when.getTime())) {
      setProblem('Enter a departure date and time.');
    } else if (!loadValid) {
      setProblem('Enter the load weight in pounds.');
    } else {
      setProblem(null);
      onSubmit({
        origin,
        destination,
        departure: when.toISOString(),
        load_lb: loadLb,
        interval_mi: interval,
      });
    }
  };

  const swap = () => {
    setOrigin(destination);
    setDestination(origin);
  };

  return (
    <form className="trip-form" onSubmit={submit} noValidate>
      <h2 className="section-title">Plan a trip</h2>

      <div className="stops">
        <div className="stop-rail" aria-hidden>
          <span className="stop-dot origin" />
          <span className="stop-line" />
          <span className="stop-dot destination" />
        </div>
        <div className="stop-fields">
          <PlaceInput label="Origin" placeholder="Origin city or address" value={origin} onChange={setOrigin} />
          <PlaceInput
            label="Destination"
            placeholder="Destination city or address"
            value={destination}
            onChange={setDestination}
          />
        </div>
        <button
          type="button"
          className="icon-button swap"
          onClick={swap}
          title="Swap origin and destination"
          aria-label="Swap origin and destination"
        >
          <SwapIcon />
        </button>
      </div>

      <div className="examples">
        <span>Try</span>
        {EXAMPLES.map((example) => (
          <button
            type="button"
            key={example.name}
            onClick={() => {
              setOrigin(example.origin);
              setDestination(example.destination);
            }}
          >
            {example.name}
          </button>
        ))}
      </div>

      <div className="row">
        <div className="field">
          <label htmlFor="departure">
            <ClockIcon size={13} /> Departure
          </label>
          <input id="departure" type="datetime-local" value={departure} onChange={(e) => setDeparture(e.target.value)} />
        </div>
        <div className="field load">
          <label htmlFor="load">
            <WeightIcon size={13} /> Load weight
          </label>
          <div className="with-unit">
            <input
              id="load"
              type="number"
              inputMode="numeric"
              min={0}
              max={150000}
              step={500}
              value={load}
              onChange={(e) => setLoad(e.target.value)}
            />
            <span>lb</span>
          </div>
        </div>
      </div>
      {loadValid && (
        <p className="load-hint">
          <InfoIcon size={13} /> {loadRuleHint(loadLb)}
        </p>
      )}

      <div className="field">
        <span className="label" id="interval-label">
          Check the weather every
        </span>
        <div className="segmented" role="radiogroup" aria-labelledby="interval-label">
          {INTERVALS.map((miles) => (
            <button
              type="button"
              key={miles}
              role="radio"
              aria-checked={interval === miles}
              className={interval === miles ? 'on' : ''}
              onClick={() => setIntervalMiles(miles)}
            >
              {miles} mi
            </button>
          ))}
        </div>
      </div>

      {problem && (
        <p className="form-problem" role="alert">
          {problem}
        </p>
      )}

      <button type="submit" className="primary" disabled={busy}>
        {busy ? (
          <>
            <span className="spinner small light" aria-hidden /> Checking routes and weather…
          </>
        ) : (
          <>
            Find the safest route <ArrowRightIcon />
          </>
        )}
      </button>
    </form>
  );
}
