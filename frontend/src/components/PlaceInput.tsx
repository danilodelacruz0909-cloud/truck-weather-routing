import { useEffect, useId, useRef, useState } from 'react';
import { searchPlaces } from '../api';
import type { Place } from '../types';

interface Props {
  label: string;
  placeholder: string;
  value: Place | null;
  onChange: (place: Place | null) => void;
}

/** Text field with place suggestions. A place counts as chosen only once picked from the list. */
export function PlaceInput({ label, placeholder, value, onChange }: Props) {
  const id = useId();
  const [text, setText] = useState(value?.label ?? '');
  const [options, setOptions] = useState<Place[]>([]);
  const [open, setOpen] = useState(false);
  const [active, setActive] = useState(0);
  const [searching, setSearching] = useState(false);
  const [failed, setFailed] = useState(false);
  const skipSearch = useRef(false);

  // Keep the text in step when the parent swaps or fills the place.
  useEffect(() => {
    if (value) {
      skipSearch.current = true;
      setText(value.label);
    }
  }, [value]);

  useEffect(() => {
    if (skipSearch.current) {
      skipSearch.current = false;
      return;
    }
    const query = text.trim();
    if (query.length < 3) {
      setOptions([]);
      return;
    }
    const controller = new AbortController();
    const timer = setTimeout(async () => {
      setSearching(true);
      try {
        const results = await searchPlaces(query, controller.signal);
        setOptions(results);
        setActive(0);
        setFailed(false);
        setOpen(true);
      } catch (error) {
        if ((error as Error).name !== 'AbortError') setFailed(true);
      } finally {
        if (!controller.signal.aborted) setSearching(false);
      }
    }, 300);
    return () => {
      clearTimeout(timer);
      controller.abort();
    };
  }, [text]);

  const choose = (place: Place) => {
    onChange(place);
    setOpen(false);
  };

  const onKeyDown = (event: React.KeyboardEvent) => {
    if (!open || options.length === 0) return;
    if (event.key === 'ArrowDown') {
      event.preventDefault();
      setActive((i) => (i + 1) % options.length);
    } else if (event.key === 'ArrowUp') {
      event.preventDefault();
      setActive((i) => (i - 1 + options.length) % options.length);
    } else if (event.key === 'Enter') {
      event.preventDefault();
      choose(options[active]);
    } else if (event.key === 'Escape') {
      setOpen(false);
    }
  };

  const showList = open && text.trim().length >= 3;
  return (
    <div className={`place${value ? ' chosen' : ''}`}>
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        type="text"
        autoComplete="off"
        spellCheck={false}
        placeholder={placeholder}
        value={text}
        role="combobox"
        aria-expanded={showList}
        aria-controls={`${id}-list`}
        aria-autocomplete="list"
        onChange={(event) => {
          setText(event.target.value);
          if (value) onChange(null);
        }}
        onFocus={() => options.length > 0 && !value && setOpen(true)}
        onBlur={() => setOpen(false)}
        onKeyDown={onKeyDown}
      />
      {searching && <span className="spinner small place-spinner" aria-hidden />}
      {showList && (
        <ul className="suggestions" id={`${id}-list`} role="listbox">
          {options.map((place, i) => {
            const [name, ...rest] = place.label.split(', ');
            return (
              <li
                key={`${place.label}-${place.lat}-${place.lon}`}
                role="option"
                aria-selected={i === active}
                className={i === active ? 'active' : ''}
                onMouseDown={(event) => {
                  event.preventDefault();
                  choose(place);
                }}
                onMouseEnter={() => setActive(i)}
              >
                <strong>{name}</strong>
                {rest.length > 0 && <span>{rest.join(', ')}</span>}
              </li>
            );
          })}
          {options.length === 0 && !searching && (
            <li className="empty">{failed ? 'Place search is unavailable. Try again.' : 'No places found.'}</li>
          )}
        </ul>
      )}
    </div>
  );
}
