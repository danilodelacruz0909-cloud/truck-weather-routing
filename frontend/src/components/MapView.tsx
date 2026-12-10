import maplibregl, { type CanvasSource, type GeoJSONSource, type Map as MapLibreMap } from 'maplibre-gl';
import { memo, useEffect, useRef, useState } from 'react';
import { formatDateTime } from '../format';
import { HeatmapRenderer } from '../heatmapRenderer';
import { LEVEL_COLOR, LEVEL_LABEL } from '../risk';
import type { Checkpoint, HeatLayer, Heatmap, LonLat, Plan, Route } from '../types';

const STYLE_URL = 'https://tiles.openfreemap.org/styles/positron';
const EMPTY: GeoJSON.FeatureCollection = { type: 'FeatureCollection', features: [] };

const LEVEL_COLOR_EXPRESSION = [
  'match',
  ['get', 'level'],
  ...Object.entries(LEVEL_COLOR).flat(),
  LEVEL_COLOR.unknown,
] as unknown as maplibregl.ExpressionSpecification;

export interface CheckpointFocus {
  index: number;
  nonce: number; // changes on every request so the same row can be focused twice
}

interface Props {
  plan: Plan | null;
  heatmap: Heatmap | null;
  selectedId: string | null;
  hour: number;
  layer: HeatLayer;
  heatVisible: boolean;
  focus: CheckpointFocus | null;
  onSelect: (routeId: string) => void;
}

function routeFeatures(plan: Plan): GeoJSON.FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: plan.routes.flatMap((route) =>
      route.segments.map((segment) => ({
        type: 'Feature' as const,
        properties: { route: route.id, level: segment.level },
        geometry: { type: 'LineString' as const, coordinates: segment.coords },
      })),
    ),
  };
}

function checkpointFeatures(route: Route): GeoJSON.FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: route.checkpoints.map((cp) => ({
      type: 'Feature' as const,
      properties: { index: cp.index, level: cp.level },
      geometry: { type: 'Point' as const, coordinates: [cp.lon, cp.lat] },
    })),
  };
}

/** Truck position at a number of hours after departure. */
function truckPosition(route: Route, hour: number): LonLat {
  const { positions, step_min } = route.timeline;
  const at = (hour * 60) / step_min;
  const i = Math.floor(at);
  if (i >= positions.length - 1) return positions[positions.length - 1];
  const [a, b, t] = [positions[i], positions[i + 1], at - i];
  return [a[0] + (b[0] - a[0]) * t, a[1] + (b[1] - a[1]) * t];
}

function truckFeatures(plan: Plan, hour: number): GeoJSON.FeatureCollection {
  return {
    type: 'FeatureCollection',
    features: plan.routes.map((route) => ({
      type: 'Feature' as const,
      properties: { route: route.id },
      geometry: { type: 'Point' as const, coordinates: truckPosition(route, hour) },
    })),
  };
}

function pointAlong(route: Route, fraction: number): LonLat {
  const coords = route.segments.flatMap((segment) => segment.coords);
  return coords[Math.min(coords.length - 1, Math.floor(coords.length * fraction))];
}

function popupContent(route: Route, cp: Checkpoint): HTMLElement {
  const root = document.createElement('div');
  root.className = 'cp-popup';
  const row = (label: string, value: string, level?: string) =>
    `<tr><th>${label}</th><td>${value}</td><td>${level ?? ''}</td></tr>`;
  const place =
    cp.index === 0 ? 'Origin' : cp.index === route.checkpoints.length - 1 ? 'Destination' : `Checkpoint ${cp.index}`;
  let body = '<p class="muted">No forecast is available for this arrival time.</p>';
  if (cp.weather && cp.detail) {
    const w = cp.weather;
    const gust = w.gust_mph === null ? '' : ` <span class="muted">gusts ${Math.round(w.gust_mph)}</span>`;
    body =
      '<table>' +
      row('Wind', `${Math.round(w.wind_mph)} mph${gust}`, LEVEL_LABEL[cp.detail.wind]) +
      row('Rain', `${w.rain_in_hr.toFixed(2)} in/hr`, LEVEL_LABEL[cp.detail.rain]) +
      row('Snow', `${w.snow_in_hr.toFixed(1)} in/hr`, LEVEL_LABEL[cp.detail.snow]) +
      (w.temp_f === null ? '' : row('Temp', `${w.temp_f} °F`)) +
      '</table>' +
      (cp.detail.load_rule ? `<p class="rule">Load rule: ${cp.detail.load_rule}.</p>` : '');
  }
  root.innerHTML =
    `<div class="cp-head"><strong>${route.name} · ${place}</strong><span>mile ${Math.round(cp.mile)}</span></div>` +
    `<div class="cp-eta">ETA ${formatDateTime(cp.eta)}</div>` +
    `<div class="cp-level" style="background:${LEVEL_COLOR[cp.level]}">${LEVEL_LABEL[cp.level]}</div>` +
    body;
  return root;
}

export const MapView = memo(function MapView(props: Props) {
  const { plan, heatmap, selectedId, hour, layer, heatVisible, focus, onSelect } = props;
  const container = useRef<HTMLDivElement>(null);
  const mapRef = useRef<MapLibreMap | null>(null);
  const [ready, setReady] = useState(false);
  const renderer = useRef<HeatmapRenderer | null>(null);
  const pauseTimer = useRef<number>(0);
  const popup = useRef<maplibregl.Popup | null>(null);
  const markers = useRef<maplibregl.Marker[]>([]);
  const routeLabels = useRef<Record<string, HTMLElement>>({});

  // Latest values for the map's event handlers, which are registered once.
  const latest = useRef({ plan, selectedId, onSelect });
  latest.current = { plan, selectedId, onSelect };

  const showPopup = (route: Route, cp: Checkpoint) => {
    popup.current?.remove();
    popup.current = new maplibregl.Popup({ offset: 12, maxWidth: '280px', focusAfterOpen: false })
      .setLngLat([cp.lon, cp.lat])
      .setDOMContent(popupContent(route, cp))
      .addTo(mapRef.current!);
  };

  // Create the map once.
  useEffect(() => {
    const map = new maplibregl.Map({
      container: container.current!,
      style: STYLE_URL,
      center: [-96, 39.5],
      zoom: 3.6,
      attributionControl: { compact: true },
    });
    mapRef.current = map;
    map.addControl(new maplibregl.NavigationControl({ showCompass: false }), 'top-right');
    map.addControl(new maplibregl.ScaleControl({ unit: 'imperial', maxWidth: 110 }), 'bottom-left');

    map.on('load', () => {
      const firstLabel = map.getStyle().layers.find((l) => l.type === 'symbol')?.id;
      map.addSource('routes', { type: 'geojson', data: EMPTY });
      map.addSource('checkpoints', { type: 'geojson', data: EMPTY });
      map.addSource('trucks', { type: 'geojson', data: EMPTY });

      const round = { 'line-cap': 'round', 'line-join': 'round' } as const;
      const none = ['==', ['get', 'route'], ''] as maplibregl.FilterSpecification;
      map.addLayer(
        { id: 'routes-hit', type: 'line', source: 'routes', layout: round, paint: { 'line-width': 18, 'line-opacity': 0 } },
        firstLabel,
      );
      map.addLayer(
        {
          id: 'routes-other',
          type: 'line',
          source: 'routes',
          layout: round,
          paint: { 'line-color': LEVEL_COLOR_EXPRESSION, 'line-width': 4, 'line-opacity': 0.55 },
        },
        firstLabel,
      );
      map.addLayer(
        {
          id: 'route-casing',
          type: 'line',
          source: 'routes',
          filter: none,
          layout: round,
          paint: { 'line-color': '#ffffff', 'line-width': 10 },
        },
        firstLabel,
      );
      map.addLayer(
        {
          id: 'route-line',
          type: 'line',
          source: 'routes',
          filter: none,
          layout: round,
          paint: { 'line-color': LEVEL_COLOR_EXPRESSION, 'line-width': 6 },
        },
        firstLabel,
      );
      map.addLayer({
        id: 'checkpoints',
        type: 'circle',
        source: 'checkpoints',
        paint: {
          'circle-radius': ['interpolate', ['linear'], ['zoom'], 4, 3.5, 7, 6, 11, 8],
          'circle-color': LEVEL_COLOR_EXPRESSION,
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 1.5,
        },
      });
      map.addLayer({
        id: 'trucks',
        type: 'circle',
        source: 'trucks',
        paint: {
          'circle-radius': 9,
          'circle-color': '#0b3b4a',
          'circle-stroke-color': '#ffffff',
          'circle-stroke-width': 2,
        },
      });
      map.addLayer({
        id: 'truck-labels',
        type: 'symbol',
        source: 'trucks',
        layout: {
          'text-field': ['get', 'route'],
          'text-font': ['Noto Sans Bold'],
          'text-size': 11,
          'text-allow-overlap': true,
          'text-ignore-placement': true,
        },
        paint: { 'text-color': '#ffffff' },
      });

      map.on('click', (event) => {
        const { plan: currentPlan, selectedId: currentId, onSelect: select } = latest.current;
        if (!currentPlan) return;
        const [checkpoint] = map.queryRenderedFeatures(event.point, { layers: ['checkpoints'] });
        const route = currentPlan.routes.find((r) => r.id === currentId);
        if (checkpoint && route) {
          showPopup(route, route.checkpoints[checkpoint.properties.index]);
          return;
        }
        const box: [maplibregl.PointLike, maplibregl.PointLike] = [
          [event.point.x - 6, event.point.y - 6],
          [event.point.x + 6, event.point.y + 6],
        ];
        const hits = map.queryRenderedFeatures(box, { layers: ['routes-hit'] }).map((f) => f.properties.route);
        const other = hits.find((id) => id !== currentId);
        if (other) select(other);
      });
      for (const id of ['checkpoints', 'routes-hit']) {
        map.on('mouseenter', id, () => (map.getCanvas().style.cursor = 'pointer'));
        map.on('mouseleave', id, () => (map.getCanvas().style.cursor = ''));
      }
      setReady(true);
    });

    return () => {
      window.clearTimeout(pauseTimer.current);
      map.remove();
      mapRef.current = null;
      setReady(false);
    };
  }, []);

  // New plan: draw routes, place markers, frame the trip.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    popup.current?.remove();
    markers.current.forEach((marker) => marker.remove());
    markers.current = [];
    routeLabels.current = {};
    (map.getSource('routes') as GeoJSONSource).setData(plan ? routeFeatures(plan) : EMPTY);
    if (!plan) return;

    const addMarker = (className: string, text: string, at: LonLat, onClick?: () => void) => {
      const element = document.createElement('div');
      element.className = className;
      element.textContent = text;
      if (onClick) element.addEventListener('click', onClick);
      markers.current.push(new maplibregl.Marker({ element }).setLngLat(at).addTo(map));
      return element;
    };

    const first = plan.routes[0];
    const start = first.checkpoints[0];
    const end = first.checkpoints[first.checkpoints.length - 1];
    addMarker('endpoint start', 'Start', [start.lon, start.lat]);
    addMarker('endpoint end', 'Destination', [end.lon, end.lat]);
    plan.routes.forEach((route, i) => {
      // Spread the labels so overlapping routes do not stack them.
      const at = pointAlong(route, 0.38 + 0.12 * i);
      routeLabels.current[route.id] = addMarker('route-label', route.id, at, () => latest.current.onSelect(route.id));
    });

    const bounds = new maplibregl.LngLatBounds();
    plan.routes.forEach((route) => route.segments.forEach((s) => s.coords.forEach((c) => bounds.extend(c))));
    map.fitBounds(bounds, { padding: { top: 80, bottom: 190, left: 70, right: 70 }, duration: 900 });
  }, [plan, ready]);

  // Selected route: highlight it and show its checkpoints.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    const id = selectedId ?? '';
    map.setFilter('routes-other', ['!=', ['get', 'route'], id]);
    map.setFilter('route-casing', ['==', ['get', 'route'], id]);
    map.setFilter('route-line', ['==', ['get', 'route'], id]);
    const route = plan?.routes.find((r) => r.id === selectedId);
    (map.getSource('checkpoints') as GeoJSONSource).setData(route ? checkpointFeatures(route) : EMPTY);
    for (const [routeId, element] of Object.entries(routeLabels.current)) {
      element.classList.toggle('selected', routeId === selectedId);
      element.classList.toggle('recommended', routeId === plan?.recommended_id);
    }
    popup.current?.remove();
  }, [plan, selectedId, ready]);

  // New heatmap grid: precompute the renderer and attach its canvas to the map.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    if (map.getLayer('heat')) map.removeLayer('heat');
    if (map.getSource('heat')) map.removeSource('heat');
    renderer.current = heatmap ? new HeatmapRenderer(heatmap) : null;
    if (!renderer.current) return;
    map.addSource('heat', {
      type: 'canvas',
      canvas: renderer.current.canvas,
      coordinates: renderer.current.corners,
      animate: false,
    });
    map.addLayer(
      { id: 'heat', type: 'raster', source: 'heat', paint: { 'raster-fade-duration': 0, 'raster-resampling': 'linear' } },
      'routes-hit',
    );
  }, [heatmap, ready]);

  // Repaint the heatmap when the hour, layer or visibility changes.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map || !renderer.current || !map.getLayer('heat')) return;
    map.setLayoutProperty('heat', 'visibility', heatVisible ? 'visible' : 'none');
    if (!heatVisible) return;
    renderer.current.draw(layer, hour);
    // The canvas source re-reads the canvas only while "playing"; pause again once idle.
    const source = map.getSource('heat') as CanvasSource;
    source.play();
    window.clearTimeout(pauseTimer.current);
    pauseTimer.current = window.setTimeout(() => source.pause(), 250);
  }, [heatmap, hour, layer, heatVisible, ready]);

  // Trucks follow the forecast slider.
  useEffect(() => {
    const map = mapRef.current;
    if (!ready || !map) return;
    (map.getSource('trucks') as GeoJSONSource).setData(plan ? truckFeatures(plan, hour) : EMPTY);
  }, [plan, hour, ready]);

  // Checkpoint chosen in the table: fly there and open its popup.
  useEffect(() => {
    const map = mapRef.current;
    const route = plan?.routes.find((r) => r.id === selectedId);
    const cp = focus && route?.checkpoints[focus.index];
    if (!ready || !map || !route || !cp) return;
    map.easeTo({ center: [cp.lon, cp.lat], zoom: Math.max(map.getZoom(), 7), duration: 700 });
    showPopup(route, cp);
    // Only a new focus request should move the map.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [focus]);

  return <div ref={container} className="map" />;
});
