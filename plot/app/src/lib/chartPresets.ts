import type { ChartConfig, ChartStyle, Dataset, SeriesMapping } from '../types';
import { numericColumnIndices } from './parse';
import { datasetView } from './rowFilter';
import { trendlineSelection } from './trendlineSelection';
import { spectralAxisPatch, spectralColumnUnit, spectralSeriesUnit } from './spectralAxis';

export const presetIds = ['scatter', 'decay', 'spectrum', 'ratio', 'arrhenius', 'power'] as const;
export type PresetId = typeof presetIds[number];

const time = /^(?:延迟时间|延迟|时间|time|delay(?:time|start)?|t)(?:[(/]?(ps|ns|[μµu]s|ms|s)\)?)?$/i;
const spectrumAxis = /^(?:nm|ev|(?:发射波长|波长|(?:emission)?wavelength|lambda|λ)(?:[(/]?nm\)?)?|(?:光子能量|能量|(?:photon)?energy)(?:[(/]?ev\)?)?|e[(/]?ev\)?)$/i;
const intensity = /^(?:counts(?:perbin|\/s)?|cps|pl|(?:pl|emission|phosphorescence|afterglow)?intensity|signal|每道计数|计数|(?:发射|磷光|余辉)?强度)(?:[(（](?:a\.?u\.?|counts|cps)[)）])?$/i;
const ratio = /^(?:bluegreenratio|flashoverxenon|ratio)$/i;
const temperatures = /^(?:ratio)?(\d+(?:\.\d+)?)k(?:\d+(?:\.\d+)?nm)?$/i;
const tempColumn = /^(?:temperaturek|temperature|tempk|温度(?:[(（]?k[)）]?)?)$/i;
const numericName = (name: string) => name.trim().replace(/[\s_-]/g, '').replace(/[[（]/g, '(').replace(/[\]）]/g, ')');

export function decayTimeUnit(label: string): string | undefined {
  return time.exec(numericName(label))?.[1]?.toLowerCase().replace(/[μu]/, 'µ');
}

interface Mapping {
  xCol: number;
  yCol: number;
  groupCol?: number;
  name?: string;
}

function looksLikeWavelengths(rows: Dataset['rows']): boolean {
  const values = rows.flatMap(([value]) => typeof value === 'number' ? [value] : []);
  const first = values[0];
  const last = values.at(-1);
  if (values.length < 3 || last === undefined || Math.min(first, last) < 200 || Math.max(first, last) > 2500) return false;
  return values.every((value, index) => !index || (value - values[index - 1]) * Math.sign(last - first) > 0);
}

function mappingForDataset(preset: PresetId, dataset: Dataset, chart: ChartConfig) {
  const headers = dataset.columns.map(numericName);
  const existing = chart.series.filter(({ datasetId }) => datasetId === dataset.id);
  const unnamedWavelength = preset === 'spectrum' && /^col1$/i.test(headers[0] ?? '') &&
    headers.filter((name) => !/^ratio/i.test(name) && temperatures.test(name)).length >= 2;
  if (preset === 'spectrum' && !existing.length && !unnamedWavelength && !headers.some((name) => spectrumAxis.test(name))) return;
  const view = datasetView(dataset);
  const numeric = numericColumnIndices(view);
  const lookup = (pattern: RegExp) => numeric.find((index) => pattern.test(headers[index]));
  let xCol: number | undefined;
  let yCols: number[];
  let groupCol = -1;
  let xLabel: string;
  let yLabel: string;
  if (preset === 'arrhenius') {
    xCol = lookup(/^(?:reciprocalT1000perK|1000\/T(?:[(（]K[−-]?1[)）])?|inverseTemperatureKinv|1\/T)$/i);
    const yCol = lookup(/^ln(?:ratio|I|intensity|counts|netcounts)$/i);
    if (xCol === undefined || yCol === undefined) return;
    const windows = headers.flatMap((item, index) =>
      /^(?:delay(?:lo|hi)s|delay(?:lo|hi)ms|window(?:start|end|lo|hi)ms|(?:start|end)ms(?:afteroff)?)$/i.test(item) ? [index] : []);
    if (windows.some((index) => new Set(view.rows.map((row) => row[index])).size > 1)) return 'windows' as const;
    xLabel = /1000/.test(headers[xCol]) ? '10³/T (K⁻¹)' : '1/T (K⁻¹)';
    yLabel = /^lnratio$/i.test(headers[yCol]) ? 'ln R' : 'ln I';
    yCols = [yCol];
  } else {
    const wide = numeric.flatMap((index) => {
      const match = temperatures.exec(headers[index]);
      return match && (preset === 'ratio' ? /^ratio/i.test(headers[index]) : !/^ratio/i.test(headers[index]))
        ? [{ index, temperature: Number(match[1]) }] : [];
    }).sort((left, right) => left.temperature - right.temperature);
    xCol = lookup(preset === 'spectrum' ? spectrumAxis : time);
    const inferred = xCol === undefined && unnamedWavelength && numeric[0] === 0 && wide.length >= 2 &&
      numeric.length === wide.length + 1 && looksLikeWavelengths(view.rows);
    if (inferred) xCol = 0;
    if (xCol === undefined && preset === 'spectrum' && existing.length) {
      // Reuse the source unit declared on the chart when the file has generic headers.
      const mappedX = existing[0].xCol;
      const unit = spectralSeriesUnit(chart, dataset.columns[mappedX]);
      if (unit && numeric.includes(mappedX) && existing.every((item) =>
        item.xCol === mappedX && item.yCol !== mappedX && numeric.includes(item.yCol))) {
        return { xLabel: unit === 'nm' ? 'λ (nm)' : 'E (eV)', yLabel: '', mappings: existing };
      }
    }
    if (xCol === undefined) return;
    xLabel = inferred ? 'λ (nm)' : dataset.columns[xCol].trim();
    yLabel = preset === 'ratio' ? 'R' : '';
    if (wide.length) {
      yCols = wide.map(({ index }) => index);
      if (preset === 'spectrum') {
        yCols.push(...numeric.filter((index) => /^phosdelay/i.test(headers[index])));
      }
    } else {
      const yCol = lookup(preset === 'ratio' ? ratio : intensity);
      if (yCol === undefined && (preset === 'spectrum' || preset === 'decay' || preset === 'power')) {
        // A manually plotted signal may use a sample name instead of “Intensity”.
        const mapped = existing.filter((series) => series.xCol === xCol && series.yCol !== xCol && numeric.includes(series.yCol));
        if (mapped.length) return { xLabel, yLabel, mappings: mapped };
      }
      if (yCol === undefined || yCol === xCol) return;
      yCols = [yCol];
      groupCol = headers.findIndex((name) => tempColumn.test(name));
    }
  }
  const mappings: Mapping[] = yCols.map((yCol) => ({ xCol, yCol, groupCol }));
  return { xLabel, yLabel, mappings };
}

export function chartPreset(preset: PresetId, chart: ChartConfig, datasets: Dataset[], makeSeries: (id: string) => SeriesMapping):
  Partial<ChartConfig> | 'columns' | 'windows' | 'units' {
  const original = { ...chart, ...spectralAxisPatch(chart) };
  const scatter = preset === 'scatter' || preset === 'arrhenius';
  const spectrum = preset === 'spectrum';
  const logarithmic = preset === 'decay' || preset === 'power';
  const fit = scatter ? 'linear' : preset === 'power' ? 'power' : 'none';
  const selectedFit = trendlineSelection(fit === 'none' ? [] : [fit]);
  const normalization = spectrum ? 'max' : 'none';
  let { series } = chart;
  let xLabel = original.xAxis.label;
  let yLabel = original.yAxis.label;
  if (preset !== 'scatter') {
    if (!datasets.length) return 'columns';
    const next: SeriesMapping[] = [];
    const axes = [];
    for (const dataset of datasets) {
      const existing = chart.series.filter(({ datasetId }) => datasetId === dataset.id);
      const match = mappingForDataset(preset, dataset, original);
      if (!match) return 'columns';
      if (match === 'windows') return match;
      axes.push(match);
      for (const mapping of match.mappings) {
        const previous = existing.find(({ xCol, yCol, groupCol }) =>
          xCol === mapping.xCol && yCol === mapping.yCol && groupCol === mapping.groupCol);
        next.push({
          ...(previous ?? makeSeries(dataset.id)), ...mapping,
          sizeCol: -1, y2: false, ...selectedFit, normalization,
        });
      }
    }
    const first = axes[0];
    // Equal axis units may have different labels, such as time_ms and 延迟时间 (ms).
    const unit = spectrum ? spectralColumnUnit : decayTimeUnit;
    const comparable = (left: string, right: string) =>
      numericName(left) === numericName(right) || (unit(left) !== undefined && unit(left) === unit(right));
    if (axes.some((axis) => !comparable(first.xLabel, axis.xLabel) || first.yLabel !== axis.yLabel)) return 'units';
    xLabel = first.xLabel;
    yLabel = first.yLabel;
    series = next;
  } else {
    series = series.map((item) => ({ ...item, ...selectedFit, normalization }));
  }
  const style: ChartStyle = {
    ...chart.style, showSymbols: scatter || spectrum, smooth: false, step: false, stack: false, showLegend: true,
    palette: scatter ? 'okabe-ito' : 'temperature', legendPosition: scatter ? 'top' : 'right',
  };
  const axis = (current: ChartConfig['xAxis'], label: string, log: boolean) => ({
    ...current, label, scale: log ? 'log' as const : 'linear' as const, min: '', max: '',
  });
  return {
    type: scatter || spectrum ? 'scatter' : 'line', series, style,
    showPeakPositions: spectrum, showSpectrumSettings: spectrum, spectrumFits: [], spectralAxis: undefined, spectralAxisPreference: undefined,
    xAxis: axis(original.xAxis, xLabel, preset === 'power'),
    yAxis: axis(original.yAxis, yLabel, logarithmic),
    y2Axis: scatter ? axis(original.y2Axis, original.y2Axis.label, false) : original.y2Axis,
  };
}
