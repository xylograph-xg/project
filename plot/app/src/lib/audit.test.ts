import { describe, expect, it } from 'vitest';
import * as XLSX from 'xlsx';
import { init } from 'echarts';
import type { FitModelKind } from '../types';
import { defaultChart, defaultSeries } from '../store/useStore';
import { scanRowFilter } from './autoStart';
import { chartPreset } from './chartPresets';
import type { MeasurementSeries } from './chartSelection';
import { buildChartOption } from './echartsOption';
import { parseProject } from './export';
import { leastSquares } from './fitLeastSquares';
import { fitCurve } from './fitModels';
import { spectrumPositionNumber } from './fitResultText';
import { datasetFromTable, inspectFile, parseCell, toImportTable } from './parse';
import { chartPlotRect, projectChartSelection } from './projectChartSelection';
import { datasetView } from './rowFilter';
import { hc, spectralAxisPatch } from './spectralAxis';
import { calculateSpectrum, fitSpectrum, spectrumAdjustmentKey, spectrumPeaks } from './spectrum';
import { extent, histogram, linearRegression, pearson } from './stats';
import { resolveChartSeries } from './xySeries';
import { calculateTrendline } from './trendline';

const functions: Record<Exclude<FitModelKind, 'mljSingle' | 'mljDouble'>, (x: number) => number> = {
  linear: (x) => 2 * x + 3,
  quadratic: (x) => x ** 2 - x + 2,
  cubic: (x) => x ** 3 - x ** 2 + x,
  quartic: (x) => 0.2 * x ** 4 + 2 * x ** 2 - x,
  quintic: (x) => 0.1 * x ** 5 - x ** 3 + 2,
  logarithmic: (x) => 4 + 2 * Math.log(x),
  reciprocal: (x) => 4 + 2 / x,
  squareRoot: (x) => 3 + Math.sqrt(x),
  exponential: (x) => 3 * Math.exp(-0.4 * x),
  exponentialGrowth: (x) => 2 + 3 * Math.exp(0.4 * x),
  exponentialDecay: (x) => 2 + 3 * Math.exp(-0.4 * x),
  doubleExponential: (x) => 3 * Math.exp(-0.7 * x) + 4 * Math.exp(-0.1 * x),
  doubleExponentialDecay: (x) => 1 + 3 * Math.exp(-0.7 * x) + 4 * Math.exp(-0.1 * x),
  power: (x) => 3 * x ** 1.5,
  gaussian: (x) => 2 + 5 * Math.exp(-0.5 * ((x - 4) / 0.8) ** 2),
  lorentzian: (x) => 2 + 5 / (1 + ((x - 4) / 0.8) ** 2),
  logistic: (x) => 2 + 5 / (1 + Math.exp(-1.2 * (x - 4))),
  hill: (x) => 2 + 5 * x ** 2 / (16 + x ** 2),
  sinusoidal: (x) => 2 + 3 * Math.sin(2.5 * x + 0.3),
};

describe('Numerical fits', () => {
  it('recovers linear regression and multicolumn least squares coefficients', () => {
    expect(linearRegression([1, 2, 3, 4], [5, 7, 9, 11])).toMatchObject({ slope: 2, intercept: 3, r2: 1 });
    const solution = leastSquares([[1, 1, 1, 1], [1, 2, 3, 4]], [5, 7, 9, 11]);
    expect(solution?.coefficients[0]).toBeCloseTo(3, 12);
    expect(solution?.coefficients[1]).toBeCloseTo(2, 12);
    expect(leastSquares([[1, 1], [2, 2]], [1, 2])).toBeNull();
  });

  it.each(Object.entries(functions))('recovers a synthetic %s curve', (kind, fn) => {
    const x = Array.from({ length: 81 }, (_, index) => 0.2 + index * 0.1);
    const fit = fitCurve(kind as FitModelKind, x, x.map(fn));
    expect(fit?.r2).toBeGreaterThan(0.9995);
    expect(fit?.predict(3.7)).toBeCloseTo(fn(3.7), 1);
  });

  it.each([false, true])('recovers MLJ vibronic energies and strengths (two modes: %s)', (double) => {
    const points = Array.from({ length: 161 }, (_, ri) => {
      const x = 2 + ri * 0.004;
      let y = 0;
      let p = Math.exp(-0.8);
      for (let v = 0; v <= 20; v++) {
        let q = double ? Math.exp(-0.55) : 1;
        for (let w = 0; w <= (double ? 20 : 0); w++) {
          const z = (2.53 - v * 0.09 - w * 0.205 - x) / 0.014;
          y += 3.4 * x ** 3 * p * q * Math.exp(-z * z / 2);
          q *= 0.55 / (w + 1);
        }
        p *= 0.8 / (v + 1);
      }
      return { x, y, ri };
    });
    const series = { sid: 's', mapping: defaultSeries('d'), name: 'PL', points, xColumn: 'E (eV)' };
    const chart = defaultChart();
    const kind: FitModelKind = double ? 'mljDouble' : 'mljSingle';
    const result = calculateTrendline(chart, series, kind);
    expect(result.residuals).toHaveLength(points.length);
    expect(result.fit?.r2).toBeGreaterThan(0.99999);
    const expected = [3.4, 2.53, 0.014, 0.09, 0.8, ...(double ? [0.205, 0.55] : [])];
    expected.forEach((value, index) => expect(result.fit?.parameters[index].value).toBeCloseTo(value, 3));
    expect(calculateTrendline(chart, { ...series, xColumn: 'Time (ms)' }, kind).error).toBe('mljEnergy');
    const wavelengthChart = { ...chart, spectralAxisPreference: { direction: 'wavelengthToEnergy' as const, density: double } };
    const wavelengths = points.map(({ x, y, ri }) => ({ x: hc / x, y: double ? y * x * x / hc : y, ri }));
    const onWavelength = calculateTrendline(wavelengthChart, { ...series, points: wavelengths, xColumn: 'λ (nm)' }, kind);
    expected.forEach((value, i) => expect(onWavelength.fit?.parameters[i].value).toBeCloseTo(value, 3));
    expect(onWavelength.residuals.map(([x]) => x)).toEqual(wavelengths.map(({ x }) => x));
    expect(onWavelength.fit?.r2).toBeGreaterThan(0.99999);
    const wavelengthSums = new Map<number, number>();
    for (const component of onWavelength.components ?? []) {
      for (const [x, y] of component.points) wavelengthSums.set(x, (wavelengthSums.get(x) ?? 0) + y);
    }
    for (const [x, y] of onWavelength.points) expect(wavelengthSums.get(x) ?? 0).toBeCloseTo(y!, 10);
    const sums = new Map<number, number>();
    const components = result.components ?? [];
    for (const { points } of components) {
      for (const [x, y] of points) sums.set(x, (sums.get(x) ?? 0) + y);
    }
    for (const [x, total] of result.points) expect(sums.get(x) ?? 0).toBeCloseTo(total!, 10);
    const mixed = components.find(({ label }) => label === (double ? '(v₁,v₂) = (1,1)' : 'v = 1'));
    const energy = 2.53 - 0.09 - (double ? 0.205 : 0);
    const nearest = mixed?.points.reduce((a, b) => Math.abs(a[0] - energy) < Math.abs(b[0] - energy) ? a : b);
    if (!nearest) throw new Error('Missing transition');
    const [x, intensity] = nearest;
    const weight = 0.8 * Math.exp(-0.8) * (double ? 0.55 * Math.exp(-0.55) : 1);
    expect(intensity).toBeCloseTo(3.4 * x ** 3 * weight * Math.exp(-0.5 * ((x - energy) / 0.014) ** 2), 3);

    const dataset = { id: 'd', name: 'PL', columns: ['E (eV)', 'PL'], rows: points.map(({ x, y }) => [x, y]) };
    const plotted = { ...chart, series: [{ ...series.mapping, trendline: kind, y2: true }] };
    const options = buildChartOption(plotted, [dataset]);
    const curves = Array.isArray(options.series) ? options.series : [];
    expect(curves.filter((line) => String(line.id).startsWith('mlj-component:'))).toHaveLength(components.length);
    expect(curves.find((line) => line.name === mixed?.label)).toMatchObject({ yAxisIndex: 1, type: 'line' });
    expect(buildChartOption({ ...plotted, showMljComponents: false }, [dataset]).series).toHaveLength(2);
  });

  it.each([1, 3, 5])('fits exactly %i vibronic peaks on the boxed source rows', (count) => {
    const rows = Array.from({ length: 201 }, (_, row) => {
      const energy = 1.92 + row * 0.004;
      let sum = 0, weight = Math.exp(-1.3);
      for (let v = 0; v < count; v++) {
        const z = (energy - 2.53 + 0.09 * v) / 0.017;
        sum += 3.4 * energy ** 3 * weight * Math.exp(-0.5 * z * z);
        weight *= 1.3 / (v + 1);
      }
      return [energy, sum + 0.4 + 0.2 * energy + (row === 120 ? 500 : 0)];
    });
    const dataset = { id: 'd', name: 'PL', columns: ['E (eV)', 'PL'], rows, rowFilter: { first: 5 } };
    const chart = { ...defaultChart(), series: [defaultSeries('d')] };
    const [series] = resolveChartSeries(chart, [datasetView(dataset)]);
    const selectedRows = rows.flatMap((_, row) => row > 39 && row < 174 && row !== 120 ? [row] : []);
    const config = { seriesId: series.mapping.id, shape: 'mlj' as const, count, baseline: 'linear' as const,
      centers: Array.from({ length: count }, (_, v) => 2.53 - v * 0.09), selectedRows };
    const result = calculateSpectrum(chart, series, config);
    if ('error' in result) throw Error(result.error);
    expect(result.count).toBe(selectedRows.length);
    expect(result.residuals.map(([x]) => x)).toEqual(selectedRows.map((row) => rows[row][0]));
    expect(result.r2).toBeGreaterThan(0.99999);
    expect(result.mlj?.components.map((component) => component.label)).toEqual(Array.from({ length: count }, (_, v) => `v = ${v}`));
    result.mlj?.components.forEach(({ center }, v) => expect(center).toBeCloseTo(2.53 - v * 0.09, 4));
    expect(result.background.slope).toBeCloseTo(0.2, 3);
    if (count === 3) {
      const wavelengthData = { ...dataset, columns: ['波长 (nm)', 'PL'], rows: rows.map(([e, y]) => [hc / e, y]) };
      const [wavelengthSeries] = resolveChartSeries(chart, [datasetView(wavelengthData)]);
      const inNm = calculateSpectrum(chart, wavelengthSeries, { ...config, centers: config.centers.map((e) => hc / e) });
      if ('error' in inNm) throw Error(inNm.error);
      expect(inNm.mlj?.values.origin).toBeCloseTo(2.53, 4);
      expect(inNm.r2).toBeGreaterThan(0.99999);
      expect(inNm.residuals.map(([x]) => x)).toEqual(selectedRows.map((row) => wavelengthData.rows[row][0]).reverse());
    }
    expect(calculateSpectrum(chart, series, { ...config, selectedRows: [] })).toEqual({ error: 'tooFew' });
  });

  it('applies MLJ parameter edits on the selected rows and reloads the same component curves', () => {
    const mapping = defaultSeries('d');
    const chart = { ...defaultChart(), series: [mapping] };
    const key = spectrumAdjustmentKey(chart, mapping);
    const selectedRows = [1, 2, 3, 4, 5, 6];
    const points = Array.from({ length: 8 }, (_, ri) => ({ x: 2.1 + ri * 0.05, y: ri + 1, ri }));
    const series = { sid: 's', mapping, name: 'PL', points };
    const mlj = { amplitude: 1.8, origin: 2.36, sigma: 0.045, modes: [{ energy: 0.08, strength: 0.7 }] };
    const parameters = { peaks: [], mlj, background: { intercept: 0.5, slope: -0.1 } };
    const fit = { seriesId: mapping.id, shape: 'mlj' as const, count: 3, baseline: 'linear' as const,
      selectedRows, adjustments: { [key]: parameters } };
    const saved = parseProject(JSON.stringify({ app: 'sciplot', version: 3, datasets: [], charts: [{ ...chart, spectrumFits: [fit] }] }));
    const result = calculateSpectrum(chart, series, saved.charts[0].spectrumFits![0]);
    if ('error' in result || !result.mlj) throw Error('Missing adjusted MLJ fit');
    const component = (x: number, v: number) => 1.8 * x ** 3 * Math.exp(-0.7) * [1, 0.7, 0.7 ** 2 / 2][v] *
      Math.exp(-0.5 * ((x - 2.36 + v * 0.08) / 0.045) ** 2);
    const total = (x: number) => 0.5 - 0.1 * x + [0, 1, 2].reduce((sum, v) => sum + component(x, v), 0);
    expect(result.mlj.values).toEqual(mlj);
    result.mlj.components.forEach(({ center, points }, v) => {
      expect(center).toBeCloseTo(2.36 - v * 0.08, 12);
      const [x, y] = points[Math.floor(points.length / 2)];
      expect(y).toBeCloseTo(component(x, v), 10);
    });
    expect(result.count).toBe(selectedRows.length);
    for (const [x, y] of result.total) expect(y).toBeCloseTo(total(x), 10);
    const mean = 4.5;
    let sse = 0, sst = 0;
    for (const row of selectedRows) {
      const { x, y } = points[row];
      const difference = y - total(x);
      expect(result.residuals[row - 1]).toEqual([x, expect.closeTo(difference, 10)]);
      sse += difference ** 2;
      sst += (y - mean) ** 2;
    }
    expect(result.r2).toBeCloseTo(1 - sse / sst, 9);
    expect(fitSpectrum(points, fit, false, { ...parameters, mlj: { ...mlj, sigma: 0 } })).toEqual({ error: 'parameters' });
  });

  it('retains manual MLJ edits and legacy eV-view adjustments across axis-only switches', () => {
    const mapping = defaultSeries('d');
    const chart = { ...defaultChart(), series: [mapping] };
    const dataset = { id: 'd', name: 'PL', columns: ['Wavelength (nm)', 'PL'],
      rows: Array.from({ length: 24 }, (_, i) => [480 + 2 * i, i + 1]) };
    const energyChart = { ...chart, ...spectralAxisPatch(chart, 'wavelengthToEnergy', false, 'eV') };
    const oldKey = spectrumAdjustmentKey(energyChart, mapping);
    expect(spectrumAdjustmentKey(chart, mapping, 'nm')).toBe(oldKey);
    expect(spectrumAdjustmentKey(energyChart, mapping, 'eV')).toBe(oldKey);
    expect(spectrumAdjustmentKey(chart, mapping, 'nmDensity')).not.toBe(oldKey);
    const mlj = { amplitude: 2.2, origin: 2.51, sigma: 0.03, modes: [] };
    const manual = { peaks: [], mlj, background: { intercept: 0, slope: 0 } };
    const fit = { seriesId: mapping.id, shape: 'mlj' as const, count: 1, baseline: 'zero' as const,
      adjustments: { [oldKey]: manual } };
    const byNm = calculateSpectrum(chart, resolveChartSeries(chart, [dataset])[0], fit);
    const byEv = calculateSpectrum(energyChart, resolveChartSeries(energyChart, [dataset])[0], fit);
    if ('error' in byNm || 'error' in byEv) throw Error('Expected manual MLJ fits in nm and eV');
    expect(byNm.mlj?.values).toEqual(mlj);
    expect(byEv.mlj?.values).toEqual(mlj);
    const inEnergyOrder = byNm.residuals.map(([nm, dy]) => [hc / nm, dy]).reverse();
    expect(byEv.residuals).toEqual(inEnergyOrder);

    const wavelengthChart = { ...chart, ...spectralAxisPatch(chart, 'energyToWavelength', false, 'nm') };
    expect(spectrumAdjustmentKey(wavelengthChart, mapping, 'nm')).toBe(spectrumAdjustmentKey(chart, mapping));
  });

  it('fits a Gaussian spectral peak and calculates all residuals', () => {
    const points = Array.from({ length: 1201 }, (_, index) => ({ x: 0.2 + index / 150, y: 0 }));
    points.forEach((point) => { point.y = functions.gaussian(point.x); });
    const fit = fitSpectrum(points, { seriesId: 's', shape: 'gaussian', count: 1, baseline: 'constant' }, false);
    if ('error' in fit) throw new Error(fit.error);
    expect(fit.peaks[0].center).toBeCloseTo(4, 3);
    expect(fit.peaks[0].fwhm).toBeCloseTo(0.8 * Math.sqrt(8 * Math.log(2)), 3);
    expect(fit.r2).toBeGreaterThan(0.99999);
    expect(fit.residuals).toHaveLength(points.length);
  });

  it('labels a weak spectral peak alongside a dominant peak', () => {
    const points = Array.from({ length: 291 }, (_, ri) => {
      const x = 360 + ri;
      const gaussianAt = (center: number) => Math.exp(-0.5 * ((x - center) / 8) ** 2);
      return { x, y: gaussianAt(445) + 0.04 * gaussianAt(535) + 0.003 * (-1) ** ri, ri };
    });
    const measured = { sid: 's', mapping: defaultSeries('d'), name: 'Spectrum', points };
    const centers = spectrumPeaks(defaultChart(), measured).map(({ x }) => x);
    expect(centers).toHaveLength(2);
    expect(Math.abs(centers[0] - 445)).toBeLessThanOrEqual(1);
    expect(Math.abs(centers[1] - 535)).toBeLessThanOrEqual(1);
  });

  it('retains a manually selected weak peak beside an asymmetric dominant band', () => {
    const points = Array.from({ length: 1201 }, (_, index) => {
      const x = 380 + index / 5;
      const gaussian = (center: number, width: number) => Math.exp(-0.5 * ((x - center) / width) ** 2);
      return { x, y: gaussian(445, 10) + 0.32 * gaussian(460, 20) + 0.045 * gaussian(535, 4) };
    });
    const fit = fitSpectrum(points, { seriesId: 's', shape: 'gaussian', count: 2,
      centers: [533, 447], baseline: 'zero' }, false);
    if ('error' in fit) throw new Error(fit.error);
    const [main, secondary] = fit.peaks;
    expect(Math.abs(main.center - 447)).toBeLessThan(3);
    expect(Math.abs(secondary.center - 535)).toBeLessThan(1);
    expect(secondary.height).toBeCloseTo(0.045, 2);
    expect(secondary.width).toBeCloseTo(4, 0);
  });

  it('reports log-normal parameters and marks each center in its component color', () => {
    const center = 480.1267;
    const rows = Array.from({ length: 221 }, (_, index) => {
      const x = 420 + index;
      const shifted = 0.75 * (x - center) / 15;
      const peak = shifted <= -1 ? 0 : 3 * Math.exp(-0.5 * (Math.log1p(shifted) / 0.75) ** 2);
      return [x, peak + 0.1 + 0.002 * x];
    });
    const dataset = { id: 'd', name: 'Log normal', columns: ['Wavelength (nm)', 'Intensity'], rows };
    const mapping = { ...defaultSeries(dataset.id), trendline: 'none' as const };
    const config = { seriesId: mapping.id, shape: 'logNormal' as const, count: 1, centers: [480], baseline: 'linear' as const };
    const result = fitSpectrum(rows.map(([x, y]) => ({ x, y })), config, false);
    if ('error' in result) throw new Error(result.error);
    const [peak] = result.peaks;
    expect(peak.center).toBeCloseTo(center, 3);
    expect(peak.height).toBeCloseTo(3, 4);
    expect(peak.shift).toBeCloseTo(center - 20, 3);
    expect(peak.width).toBeCloseTo(15, 3);
    expect(peak.extra).toBeCloseTo(0.75, 4);
    expect(result.background.intercept).toBeCloseTo(0.1, 4);
    expect(result.background.slope).toBeCloseTo(0.002, 6);

    const chart = { ...defaultChart(), series: [mapping], spectrumFits: [config], showSpectrumComponents: true };
    const series = buildChartOption(chart, [dataset]).series;
    if (!Array.isArray(series)) throw new Error('Missing chart series');
    const component = series[2];
    if (component.type !== 'line') throw new Error('Missing peak component');
    expect(series[1]).not.toHaveProperty('markLine');
    expect(series[3]).toMatchObject({ name: component.name, itemStyle: { color: component.lineStyle?.color },
      data: [{ name: 'x_c = 480.1' }] });
    expect(series[4]).toMatchObject({ name: component.name, itemStyle: { color: component.lineStyle?.color },
      data: [{ name: 'x₀ = 460.1', value: [expect.closeTo(center - 20, 3), 0] }] });
    expect(buildChartOption({ ...chart, showSpectrumComponents: false }, [dataset]).series).toHaveLength(2);
  });

  it('recomputes the total and residuals from adjusted peaks and saves their axis-specific parameters', () => {
    const chart = defaultChart();
    const points = Array.from({ length: 101 }, (_, ri) => {
      const x = 400 + ri;
      return { x, y: 2 * Math.exp(-0.5 * ((x - 450) / 8) ** 2), ri };
    });
    const mapping = defaultSeries('d');
    const series = { sid: 's', mapping, name: 'Spectrum', points };
    const key = spectrumAdjustmentKey(chart, mapping);
    const parameters = { peaks: [{ center: 450, width: 8, height: 1 }], background: { intercept: 0, slope: 0 } };
    const fit = { seriesId: mapping.id, shape: 'gaussian' as const, count: 1, baseline: 'zero' as const,
      adjustments: { [key]: parameters } };
    const adjusted = calculateSpectrum(chart, series, fit);
    if ('error' in adjusted) throw new Error(adjusted.error);
    expect(adjusted.peaks[0].height).toBe(1);
    expect(adjusted.total).toContainEqual([450, 1]);
    expect(adjusted.residuals).toContainEqual([450, 1]);
    expect(adjusted.r2).toBeLessThan(0.8);
    const restored = calculateSpectrum(chart, series, { ...fit, adjustments: undefined });
    if ('error' in restored) throw new Error(restored.error);
    expect(restored.r2).toBeGreaterThan(0.9999);
    const saved = { ...chart, series: [mapping], spectrumFits: [fit] };
    const converted = { ...saved, ...spectralAxisPatch(saved, 'wavelengthToEnergy') };
    expect(spectrumAdjustmentKey(converted, mapping)).not.toBe(key);
    expect(spectralAxisPatch(converted).spectrumFits?.[0].adjustments?.[key]).toEqual(parameters);
    const project = parseProject(JSON.stringify({ app: 'sciplot', version: 3, datasets: [], charts: [saved] }));
    expect(project.charts[0].spectrumFits?.[0].adjustments?.[key]).toEqual(parameters);
  });

  it('rounds spectral labels to the display unit and preserves small nonzero widths', () => {
    expect(spectrumPositionNumber(506, 'nm')).toBe('506');
    expect(spectrumPositionNumber(2.449762, 'eV')).toBe('2.45');
    expect(spectrumPositionNumber(2.491762, 'eV')).toBe('2.492');
    expect(spectrumPositionNumber(0.0001287, 'eV')).toBe('0.00013');
    expect(spectrumPositionNumber(0.167834)).toBe('0.1678');
  });

  it('uses original points for trendline residuals and R² after sampling', () => {
    const chart = defaultChart();
    const points = Array.from({ length: 1500 }, (_, ri) => {
      const x = 0.1 + ri / 160;
      return { ri, x, y: functions.gaussian(x) + (ri === 1 ? 11 : 0) };
    });
    const result = calculateTrendline(chart, { sid: 's', mapping: defaultSeries('d'), name: 's', points }, 'gaussian');
    expect(result.residuals).toHaveLength(points.length);
    expect(result.fit?.r2).toBeLessThan(0.99);
    expect(result.fit?.r2).toBeGreaterThan(0.9);
  });
});

describe('Import and chart regression checks', () => {
  it('selects plotted coordinates and retains original row numbers after screening and normalization', () => {
    const dataset = { id: 'd', name: 'Measured', columns: ['X', 'Signal'],
      rows: [[10, 100], [20, 4], [30, 8], [40, 2]], rowFilter: { first: 2 } };
    const chart = { ...defaultChart(), series: [{ ...defaultSeries(dataset.id), normalization: 'max' as const, trendline: 'none' as const }] };
    const measurements: MeasurementSeries[] = [];
    const inst = init(null, undefined, { renderer: 'svg', ssr: true, width: 450, height: 340 });
    try {
      inst.setOption(buildChartOption(chart, [datasetView(dataset)], undefined, { measurements }));
      const grid = chartPlotRect(inst)!;
      const left = inst.convertToPixel({ xAxisIndex: 0 }, 25);
      const right = inst.convertToPixel({ xAxisIndex: 0 }, 35);
      const bounds = { x: (left - grid.x) / grid.width, y: 0, width: (right - left) / grid.width, height: 1 };
      expect(projectChartSelection(inst, grid, bounds, measurements, [dataset], {}, chart.type).points).toEqual([
        { x: 30, y: 1, row: 2, series: 'Signal', datasetId: dataset.id },
      ]);
      expect(projectChartSelection(inst, grid, bounds, measurements, [dataset], { Signal: false }, chart.type).points).toEqual([]);
    } finally {
      inst.dispose();
    }
  });

  it('imports the wavelength header below a Chinese SPC RawData title', async () => {
    const ascii = new TextEncoder();
    const bytes = Uint8Array.from([...ascii.encode('"scan.spc - RawData"\r\n"'),
      0xb2, 0xa8, 0xb3, 0xa4, ...ascii.encode('(nm)","'), 0xce, 0xfc, 0xca, 0xd5, 0xd6, 0xb5,
      ...ascii.encode('"\r\n230.00,-0.06792\r\n230.50,-0.06232')]);
    const [sheet] = await inspectFile({ name: 'scan.txt', buffer: bytes.buffer }, true);
    const dataset = datasetFromTable(sheet.read(), 'd');
    expect(dataset.columns).toEqual(['波长(nm)', '吸收值']);
    expect(dataset.rows).toEqual([[230, -0.06792], [230.5, -0.06232]]);
  });

  it('preserves text identifiers and recognizes an instrument preamble', () => {
    expect(parseCell(' 001 ')).toBe('001');
    expect(parseCell('1.25e2')).toBe(125);
    expect(parseCell(' ')).toBeNull();
    expect(datasetFromTable(toImportTable('data', [['ID', 'Signal'], ['001', '1.2'], ['12', '']], true), 'd'))
      .toMatchObject({ columns: ['ID', 'Signal'], textColumns: [0], rows: [['001', 1.2], ['12', null]] });
    const preamble = toImportTable('scan', [['X axis', 'nm'], ['Y axis', 'Signal'], ['Start', '1'], ['Stop', '5'], ['1', '2']], true);
    expect(preamble).toMatchObject({ fixedHeader: true, skippedPreambleRows: 4, columns: ['nm', 'Signal'], rows: [['1', '2']] });
  });

  it('reads lazy Excel sheets and keeps number formats in identifier columns', async () => {
    const workbook = XLSX.utils.book_new();
    const first = XLSX.utils.aoa_to_sheet([['ID', 'Y'], [7, 12.34], [42, 3]]);
    first.A2.z = '0000';
    XLSX.utils.book_append_sheet(workbook, first, 'One');
    XLSX.utils.book_append_sheet(workbook, XLSX.utils.aoa_to_sheet([['X', 'Y'], [1, 2]]), 'Two');
    const buffer: ArrayBuffer = XLSX.write(workbook, { type: 'array', bookType: 'xlsx' });
    const sheets = await inspectFile({ name: 'book.xlsx', buffer }, true);
    expect(sheets.map(({ sheet }) => sheet)).toEqual(['One', 'Two']);
    expect(datasetFromTable(sheets[0].read(), 'd').rows).toEqual([['0007', 12.34], ['42', 3]]);
    expect(datasetFromTable(sheets[1].read(), 'e').rows).toEqual([[1, 2]]);
  });

  it('detects the start row and respects a final row filter', () => {
    const dataset = { id: 'd', name: 'scan', columns: ['signal'], rows: [10, 10, 10, 10, 10, 2, 2, 2, 2, 2].map((y) => [y]) };
    const rule = { column: 0, plateauPoints: 5, mode: 'drop' as const };
    expect(scanRowFilter(dataset, rule)).toMatchObject({ first: 6, autoStart: rule });
    expect(scanRowFilter({ ...dataset, rowFilter: { last: 5 } }, rule)).toBe('beyondEnd');
  });

  it('restores saved axis bounds even when equivalent limits are formatted differently', () => {
    const defaults = defaultChart();
    const original = { ...defaults, xAxis: { ...defaults.xAxis, label: 'nm', min: '400.0', max: '700.00' } };
    const converted = { ...original, ...spectralAxisPatch(original, 'wavelengthToEnergy', false, 'eV') };
    expect(Number(converted.xAxis.min)).toBeCloseTo(hc / 700, 12);
    converted.xAxis.max = Number(converted.xAxis.max).toFixed(15);
    expect(spectralAxisPatch(converted).xAxis).toMatchObject({ label: 'nm', min: '400.0', max: '700.00' });
  });

  it('applies common presets to native energy spectra and manually mapped sample signals', () => {
    const mapping = { ...defaultSeries('sample'), yCol: 2 };
    const chart = { ...defaultChart(), series: [mapping] };
    const data = { id: 'sample', name: 'sample', columns: ['Photon energy [eV]', 'Background', 'Film A'],
      rows: [[2.1, 0.1, 3], [2.2, 0.2, 4], [2.3, 0.3, 2]] };
    const preset = (kind: 'spectrum' | 'decay', columns: string[]) =>
      chartPreset(kind, chart, [{ ...data, columns }], defaultSeries);
    expect(preset('spectrum', data.columns)).toMatchObject({ showSpectrumSettings: true,
      xAxis: { label: 'Photon energy [eV]' }, series: [{ id: mapping.id, yCol: 2, normalization: 'max' }] });
    expect(preset('decay', ['Delay time [ms]', 'Background', 'Film A'])).toMatchObject({
      yAxis: { scale: 'log' }, series: [{ id: mapping.id, yCol: 2, trendline: 'none' }] });
    expect(preset('spectrum', ['Time (s)', 'Background', 'Film A'])).toBe('columns');
    const unitless = { ...data, columns: ['X', 'Background', 'Film A'] };
    expect(chartPreset('spectrum', chart, [unitless], defaultSeries)).toBe('columns');
    const declared = { ...chart, ...spectralAxisPatch(chart, 'wavelengthToEnergy', false, 'E (eV)') };
    expect(chartPreset('spectrum', declared, [unitless], defaultSeries)).toMatchObject({
      xAxis: { label: 'λ (nm)' }, series: [{ id: mapping.id, xCol: 0, yCol: 2 }], spectralAxis: undefined });
  });

  it('starts phosphorescence spectra as normalized scatter plots and hides groups without removing their mappings', () => {
    const dataset = { id: 'd', name: 'Spectrum', columns: ['Wavelength (nm)', 'Intensity', 'Temperature'],
      rows: [[400, -20, '110 K'], [450, 10, '110 K'], [650, 6, '220 K'], [700, 12, '220 K'], [900, null, '110 K']] };
    const original = defaultChart();
    const preset = chartPreset('spectrum', original, [dataset], defaultSeries);
    if (typeof preset === 'string') throw new Error(preset);
    const chart = { ...original, ...preset };
    expect(chart).toMatchObject({ type: 'scatter', showPeakPositions: true, showSpectrumSettings: true, spectrumFits: [],
      series: [{ trendline: 'none', normalization: 'max' }] });
    expect(buildChartOption(chart, [dataset]).series).toMatchObject([
      { type: 'scatter', name: '110 K', data: [[400, -2, 0, 0], [450, 1, 1, 0]] },
      { type: 'scatter', name: '220 K', data: [[650, 0.5, 2, 0], [700, 1, 3, 0]] },
    ]);

    const hidden = { ...chart, series: [{ ...chart.series[0], hiddenGroups: ['220 K'] }] };
    expect(buildChartOption(hidden, [dataset]).series).toMatchObject([{ name: '110 K' }]);
    expect(buildChartOption(chart, [dataset]).series).toHaveLength(2);
  });

  it('migrates the original single fit field on import', () => {
    const fit = { seriesId: 's', shape: 'gaussian', count: 1 };
    const project = parseProject(JSON.stringify({ app: 'sciplot', version: 2, datasets: [], charts: [{ spectrumFit: fit }] }));
    expect(project.charts[0]).toEqual({ spectrumFits: [fit] });
  });

  it('builds a heatmap with over 125,000 cells and computes pairwise statistics', () => {
    const chart = { ...defaultChart(), type: 'heatmap' as const, series: [defaultSeries('d')] };
    const dataset = { id: 'd', name: 'large', columns: Array.from({ length: 10 }, (_, col) => String(col)),
      rows: Array.from({ length: 15_000 }, (_, row) => Array.from({ length: 10 }, (_, col) => row + col)) };
    expect(buildChartOption(chart, [dataset]).series).toMatchObject([{ type: 'heatmap', data: expect.any(Array) }]);
    const data = Float64Array.from({ length: 150_000 }, (_, index) => index);
    expect(extent(data)).toEqual([0, 149_999]);
    expect(histogram(Array.from(data), 10).reduce((total, bin) => total + bin.count, 0)).toBe(150_000);
    expect(pearson([1, NaN, 2, 3], [3, 9, 2, 1])).toBeCloseTo(-1, 12);
  });
});
