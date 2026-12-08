import type { MljParameters, SpectrumBaseline, SpectrumParameters } from '../types';
import { hc, type MljFitAxis } from './spectralAxis';
import { fitFromSeeds, leastSquares } from './fitLeastSquares';

// At the upper fit bound S = 5, the omitted Poisson mass above v = 24 is < 2e-10.
const cutoff = 24;
function progression(s: number, last = cutoff) {
  const weights = [Math.exp(-s)];
  for (let v = 1; v <= last; v++) weights.push(weights[v - 1] * s / v);
  return weights;
}

function lowerBound(xs: number[], value: number) {
  let lo = 0, hi = xs.length;
  while (lo < hi) {
    const mid = (lo + hi) >>> 1;
    if (xs[mid] < value) lo = mid + 1;
    else hi = mid;
  }
  return lo;
}

interface Transition {
  v: number;
  w: number;
  center: number;
  weight: number;
}

export interface MljComponent {
  label: string;
  center: number;
  points: [number, number][];
}

function transitions(shape: number[], count?: number) {
  const [origin, , energy1 = 0, s1 = 0, energy2 = 0, s2 = 0] = shape;
  const lines: Transition[] = [];
  const first = progression(s1, count === undefined ? cutoff : count - 1);
  const second = s2 ? progression(s2) : [1];
  for (const [v, p] of first.entries()) {
    for (const [w, q] of second.entries()) {
      if (count !== undefined || p * q > 1e-12) lines.push({ v, w, center: origin - v * energy1 - w * energy2, weight: p * q });
    }
  }
  return lines;
}

// Both the total and the individual transitions use the same Gaussian on a sorted grid.
function sampleLine(xs: number[], { center, weight }: Transition, sigma: number,
  visit: (index: number, value: number) => void) {
  const end = center + 8 * sigma;
  for (let i = lowerBound(xs, center - 8 * sigma); i < xs.length && xs[i] <= end; i++) {
    const z = (xs[i] - center) / sigma;
    visit(i, weight * Math.exp(-0.5 * z * z));
  }
}

function envelope(lines: Transition[], sigma: number, energyScale: number, xs: number[]) {
  const values = new Float64Array(xs.length);
  for (const line of lines) sampleLine(xs, line, sigma, (i, value) => { values[i] += value; });
  return values.map((value, i) => value * (xs[i] / energyScale) ** 3);
}

function energyAt(x: number, axis: MljFitAxis): number {
  return axis === 'eV' ? x : hc / x;
}

// I_E dE = I_λ dλ. Apply the Jacobian only for spectra marked as densities.
function densityFactor(x: number, axis: MljFitAxis): number {
  return axis === 'nmDensity' ? x * x / hc : 1;
}

export function fitMlj(xs: number[], ys: number[], double: boolean,
  spectrum?: { count: number; centers?: number[]; baseline: SpectrumBaseline }, axis: MljFitAxis = 'eV') {
  const sorted = xs.map((x, i) => ({ x: energyAt(x, axis), y: ys[i] * densityFactor(x, axis) })).sort((a, b) => a.x - b.x);
  if (sorted.some(({ x, y }) => !(x > 0) || !Number.isFinite(x) || !Number.isFinite(y))) return;
  const energies = sorted.map(({ x }) => x);
  const max = energies[energies.length - 1];
  const span = max - energies[0];
  const scale = sorted.reduce((a, { y }) => Math.max(a, Math.abs(y)), 0);
  if (!(scale > 0 && span > 0) || sorted.every(({ y }) => y === sorted[0].y)) return;
  const target = sorted.map(({ y }) => y / scale);
  const count = spectrum?.count;
  const backgroundColumns: Float64Array[] = [];
  if (spectrum && spectrum.baseline !== 'zero') {
    backgroundColumns.push(new Float64Array(energies.length).fill(1));
    if (spectrum.baseline === 'linear') backgroundColumns.push(Float64Array.from(energies, (x) => (x - energies[0]) / span));
  }
  const evaluate = (shape: number[]) => {
    const values = envelope(transitions(shape, count), shape[1], max, energies);
    if (backgroundColumns.length) {
      const solution = leastSquares([values, ...backgroundColumns], target);
      if (!solution || solution.coefficients[0] <= 0) return null;
      if (spectrum?.baseline !== 'constant' || solution.coefficients[1] >= 0 || target.some((y) => y < 0)) return solution;
      // A negative constant background on nonnegative data reaches its optimum at zero.
    }
    let xy = 0, xx = 0;
    for (let i = 0; i < values.length; i++) {
      xy += values[i] * target[i];
      xx += values[i] ** 2;
    }
    const a = xy / xx;
    if (!(a > 0 && Number.isFinite(a))) return null;
    let error = 0;
    for (let i = 0; i < values.length; i++) error += (a * values[i] - target[i]) ** 2;
    return { coefficients: [a], error };
  };

  // Locate plausible 0–0 lines and mode spacings after removing the photon-energy factor.
  const reduced = target.map((y, i) => y / (energies[i] / max) ** 3);
  const top = reduced.reduce((a, b) => Math.max(a, b), 0);
  if (!(top > 0)) return;
  const peaks = energies.filter((_, i) => reduced[i] > top * 0.04 &&
    reduced[i] >= (reduced[i - 1] ?? -Infinity) && reduced[i] > (reduced[i + 1] ?? -Infinity));
  const guesses = spectrum?.centers?.map((x) => energyAt(x, axis)).sort((a, b) => b - a);
  const origin = guesses?.[0] ?? peaks.at(-1) ?? max;
  const gaps = peaks.slice(-3, -1).map((e) => origin - e).sort((a, b) => a - b);
  const seed = (center: number, width: number, e1: number, e2: number) =>
    double ? [center, width, e1, 0.65, e2, 0.65] : [center, width, e1, 0.85];
  const mode = guesses && guesses.length > 1 ? (origin - guesses[guesses.length - 1]) / (guesses.length - 1) : gaps[0] || span * 0.16;
  const seeds = [
    seed(origin, mode * 0.2, mode, gaps[1] || mode * 1.8),
    seed(origin, mode * 0.35, mode * 0.5, mode),
    seed(origin, span * 0.05, span * 0.10, span * 0.21),
    seed(origin + span * 0.08, span * 0.09, span * 0.14, span * 0.29),
  ];
  const energy = { min: span * 0.001, max: span };
  const strength = { min: 0, max: 5 };
  const bounds = [{ min: energies[0], max: max + span }, { min: span * 0.0005, max: span }, energy, strength];
  const steps = [0.018 * span, 0.01 * span, 0.016 * span, 0.24];
  if (double) { bounds.push(energy, strength); steps.push(0.02 * span, 0.24); }
  const dimensions = count === 1 ? 2 : bounds.length;
  const fit = fitFromSeeds(bounds.slice(0, dimensions), seeds.map((seed) => seed.slice(0, dimensions)), steps.slice(0, dimensions), evaluate);
  if (!fit) return;
  const [e0, sigma, e1, s1, e2, s2] = fit.shape;
  const amplitude = fit.coefficients[0] * scale;
  const slope = (fit.coefficients[2] ?? 0) * scale / span;
  const offset = (fit.coefficients[1] ?? 0) * scale;
  const modes = (count === 1 ? [] : double ? [[e1, s1], [e2, s2]] : [[e1, s1]]).sort(([a], [b]) => a - b);
  return mljModel({
    origin: e0, sigma, amplitude: amplitude / max ** 3,
    modes: modes.map(([energy, strength]) => ({ energy, strength })),
  }, { intercept: offset - slope * energies[0], slope }, count, axis);
}

export function mljModel(values: MljParameters, background: SpectrumParameters['background'], count?: number, axis: MljFitAxis = 'eV') {
  const { origin: e0, amplitude, sigma, modes } = values;
  const double = modes.length === 2;
  // Order the quantum numbers the same way as the reported mode energies.
  const lines = transitions([e0, sigma, ...modes.flatMap(({ energy, strength }) => [energy, strength])], count).sort((a, b) => b.center - a.center);
  function sampleComponents(xs: number[]): MljComponent[] {
    // sampleLine searches ascending energies; preserve the original plotted x values exactly.
    const energies = axis === 'eV' ? xs : xs.map((x) => energyAt(x, axis)).reverse();
    return lines.flatMap((line) => {
      const points: [number, number][] = [];
      sampleLine(energies, line, sigma, (i, value) => {
        const x = xs[axis === 'eV' ? i : xs.length - 1 - i];
        points.push([x, amplitude * energies[i] ** 3 * value / densityFactor(x, axis)]);
      });
      if (axis !== 'eV') points.reverse();
      if (!points.length && count === undefined) return [];
      const label = double ? `(v₁,v₂) = (${line.v},${line.w})` : `v = ${line.v}`;
      return [{ label, center: line.center, points }];
    });
  }
  return {
    values,
    equation: double
      ? 'I = A E³ ΣᵥΣ𝓌 Pᵥ(S₁)P𝓌(S₂) exp[−(E₀ − vε₁ − wε₂ − E)²/(2σ²)]\nPᵥ(S) = exp(−S) Sᵛ/v!,  v,w = 0…24'
      : `I = A E³ Σᵥ Pᵥ(S₁) exp[−(E₀ − vε₁ − E)²/(2σ²)]\nPᵥ(S) = exp(−S) Sᵛ/v!,  v = 0…${count === undefined ? cutoff : count - 1}`,
    parameters: [
      { symbol: 'A', value: amplitude }, { symbol: 'E₀ (eV)', value: e0 },
      { symbol: 'σ (eV)', value: sigma },
      ...modes.flatMap(({ energy, strength }, i) => [
        { symbol: i ? 'ε₂ (eV)' : 'ε₁ (eV)', value: energy }, { symbol: i ? 'S₂' : 'S₁', value: strength },
      ]),
    ],
    background,
    sampleComponents,
    predict: (x: number) => {
      const e = energyAt(x, axis);
      return (background.intercept + background.slope * e + amplitude * envelope(lines, sigma, 1, [e])[0]) / densityFactor(x, axis);
    },
  };
}
