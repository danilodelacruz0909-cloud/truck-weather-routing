import type { HeatLayer, Heatmap } from './types';

/**
 * Draws the weather grid onto a canvas that MapLibre shows as a map layer.
 *
 * Everything that depends only on the grid (which pixels are covered, their
 * Gaussian blend weights over nearby nodes and edge fade) is computed once. A frame is then one
 * short pass over the covered pixels, which keeps slider drags and playback
 * smooth. Frames between two forecast hours are blended, so playback has no
 * visible steps.
 */

const MAX_CANVAS_PX = 360; // the field is smooth, so the GPU can upscale it

// Colour and opacity at scores 0, 0.5, 1, 2, 3 and 4 (Low ... No Travel).
const STOPS: [number, number, number, number, number][] = [
  [0.0, 46, 158, 91, 0.1],
  [0.5, 46, 158, 91, 0.22],
  [1.0, 224, 176, 0, 0.5],
  [2.0, 240, 127, 27, 0.6],
  [3.0, 215, 38, 61, 0.68],
  [4.0, 123, 31, 162, 0.76],
];
const LOOKUP_SIZE = 256;
const TAPS = 16; // grid nodes blended into each pixel (4 x 4)
const SIGMA_CELLS = 0.62; // width of the blend, in grid cells

/** Colour (packed 0x00BBGGRR) and opacity (0-255) for each lookup entry. */
function buildLookup(): { rgb: Uint32Array; alpha: Uint8Array } {
  const rgb = new Uint32Array(LOOKUP_SIZE);
  const alpha = new Uint8Array(LOOKUP_SIZE);
  for (let i = 0; i < LOOKUP_SIZE; i++) {
    const score = (i / (LOOKUP_SIZE - 1)) * 4;
    let k = 0;
    while (k < STOPS.length - 2 && score > STOPS[k + 1][0]) k++;
    const a = STOPS[k];
    const b = STOPS[k + 1];
    const t = Math.min(1, Math.max(0, (score - a[0]) / (b[0] - a[0])));
    const mix = (c: number) => Math.round(a[c] + (b[c] - a[c]) * t);
    rgb[i] = mix(1) | (mix(2) << 8) | (mix(3) << 16);
    alpha[i] = Math.round((a[4] + (b[4] - a[4]) * t) * 255);
  }
  return { rgb, alpha };
}

const LOOKUP = buildLookup();
/** Smoothstep easing for the corridor-edge fade. */
const smooth = (t: number) => t * t * (3 - 2 * t);
const mercatorY = (latDeg: number) => Math.log(Math.tan(Math.PI / 4 + (latDeg * Math.PI) / 360));
const latFromMercatorY = (y: number) => ((2 * Math.atan(Math.exp(y)) - Math.PI / 2) * 180) / Math.PI;

export class HeatmapRenderer {
  readonly canvas: HTMLCanvasElement;
  /** Corners for a MapLibre canvas source: NW, NE, SE, SW as [lon, lat]. */
  readonly corners: [[number, number], [number, number], [number, number], [number, number]];
  readonly hours: number;

  private readonly ctx: CanvasRenderingContext2D;
  private readonly image: ImageData;
  private readonly rgba: Uint32Array; // the image's pixels, one 32-bit value each

  // Per covered pixel, fixed for the grid: where it is, the 16 grid nodes
  // around it with their weights, and how strongly it fades at the corridor edge.
  private readonly pixelIndex: Uint32Array;
  private readonly pixelNode: Uint16Array;
  private readonly pixelWeight: Float32Array;
  private readonly pixelFade: Float32Array;

  private readonly frames: Record<HeatLayer, Int8Array[]>;
  private readonly nodeValue: Float32Array; // lookup position per node for the current frame
  private readonly frameScale: number; // forecast score (0-40) to lookup position

  constructor(data: Heatmap) {
    const { south, west, step_lat, step_lon, rows, cols, nodes } = data.grid;
    const north = south + (rows - 1) * step_lat;
    const east = west + (cols - 1) * step_lon;
    this.corners = [
      [west, north],
      [east, north],
      [east, south],
      [west, south],
    ];
    this.hours = data.hours;

    // The map is Web Mercator, so canvas rows are evenly spaced in Mercator y.
    const yNorth = mercatorY(north);
    const ySouth = mercatorY(south);
    const aspect = (((east - west) * Math.PI) / 180) / (yNorth - ySouth);
    const w = Math.max(2, Math.round(aspect >= 1 ? MAX_CANVAS_PX : MAX_CANVAS_PX * aspect));
    const h = Math.max(2, Math.round(aspect >= 1 ? MAX_CANVAS_PX / aspect : MAX_CANVAS_PX));

    this.canvas = document.createElement('canvas');
    this.canvas.width = w;
    this.canvas.height = h;
    this.ctx = this.canvas.getContext('2d')!;
    this.image = this.ctx.createImageData(w, h);
    this.rgba = new Uint32Array(this.image.data.buffer);

    // Nodes outside the corridor share one extra slot whose value stays 0.
    const outside = nodes.length;
    const nodeAt = new Uint16Array(rows * cols).fill(outside);
    nodes.forEach((gridIndex, i) => (nodeAt[gridIndex] = i));
    this.nodeValue = new Float32Array(nodes.length + 1);

    const index: number[] = [];
    const node: number[] = [];
    const weight: number[] = [];
    const fade: number[] = [];
    const taps = new Float32Array(TAPS);
    const tapNode = new Uint16Array(TAPS);
    for (let y = 0; y < h; y++) {
      const lat = latFromMercatorY(yNorth - ((y + 0.5) / h) * (yNorth - ySouth));
      const fr = (lat - south) / step_lat;
      const r0 = Math.floor(fr) - 1;
      for (let x = 0; x < w; x++) {
        const fc = ((x + 0.5) / w) * (cols - 1);
        const c0 = Math.floor(fc) - 1;
        // Gaussian weights over the 4 x 4 nodes around the pixel.
        let total = 0;
        let covered = 0;
        for (let k = 0; k < TAPS; k++) {
          const r = r0 + (k >> 2);
          const c = c0 + (k & 3);
          const inside = r >= 0 && r < rows && c >= 0 && c < cols;
          const gauss = Math.exp(-((r - fr) ** 2 + (c - fc) ** 2) / (2 * SIGMA_CELLS ** 2));
          tapNode[k] = inside ? nodeAt[r * cols + c] : outside;
          taps[k] = tapNode[k] === outside ? 0 : gauss;
          total += gauss;
          covered += taps[k];
        }
        const coverage = covered / total;
        if (coverage < 0.02) continue; // outside the corridor: stays transparent
        index.push(y * w + x);
        for (let k = 0; k < TAPS; k++) {
          node.push(tapNode[k]);
          weight.push(taps[k] / covered);
        }
        // Fade out smoothly towards the corridor edge instead of ending in a hard line.
        fade.push(smooth(Math.min(1, coverage * 1.3)));
      }
    }
    this.pixelIndex = Uint32Array.from(index);
    this.pixelNode = Uint16Array.from(node);
    this.pixelWeight = Float32Array.from(weight);
    this.pixelFade = Float32Array.from(fade);

    const toFrames = (layer: number[][]) => layer.map((frame) => Int8Array.from(frame));
    this.frameScale = (LOOKUP_SIZE - 1) / (4 * data.scale);
    this.frames = {
      risk: toFrames(data.layers.risk),
      wind: toFrames(data.layers.wind),
      rain: toFrames(data.layers.rain),
      snow: toFrames(data.layers.snow),
    };
  }

  /** Paint one layer at a (possibly fractional) hour after the start. */
  draw(layer: HeatLayer, hour: number): void {
    const frames = this.frames[layer];
    const clamped = Math.min(this.hours, Math.max(0, hour));
    const h0 = Math.floor(clamped);
    const before = frames[h0];
    const after = frames[Math.min(this.hours, h0 + 1)];
    const blend = clamped - h0;
    const { nodeValue, pixelIndex, pixelNode, pixelWeight, pixelFade, rgba, frameScale } = this;

    // Blend the two surrounding forecast hours once per node, not once per pixel.
    let hasForecast = false;
    for (let n = 0; n < before.length; n++) {
      const a = before[n];
      const b = after[n];
      const known = a >= 0 && b >= 0;
      hasForecast ||= known;
      nodeValue[n] = known ? (a + (b - a) * blend) * frameScale : 0;
    }
    if (!hasForecast) {
      rgba.fill(0); // beyond the forecast horizon
      this.ctx.putImageData(this.image, 0, 0);
      return;
    }

    const { rgb, alpha } = LOOKUP;
    for (let i = 0, k = 0; i < pixelIndex.length; i++) {
      let value = 0.5;
      for (const end = k + TAPS; k < end; k++) value += pixelWeight[k] * nodeValue[pixelNode[k]];
      const entry = value | 0;
      rgba[pixelIndex[i]] = rgb[entry] | (((alpha[entry] * pixelFade[i]) | 0) << 24);
    }
    this.ctx.putImageData(this.image, 0, 0);
  }
}
