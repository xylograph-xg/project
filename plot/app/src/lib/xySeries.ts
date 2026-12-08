import type { ChartConfig, Dataset, SeriesMapping, SpectralAxisDirection, SpectralAxisPreference } from '../types';
import { compatibleSpectralColumn, convertSpectralSeries, spectralDirections } from './spectralAxis';
import { datasetView, viewSourceRows } from './rowFilter';

export interface XYPoint {
  x: number | string;
  y: number;
  err?: number;
  size?: number;
  /** original row index in the dataset — used for drag-editing */
  ri: number;
  sourceRow?: number;
}

export interface ResolvedSeries {
  /** stable id: `m:<mappingId>` or `m:<mappingId>:<group>` */
  sid: string;
  name: string;
  points: XYPoint[];
  mapping: SeriesMapping;
  xColumn?: string;
}

const resolvedDatasets = new WeakMap<Dataset, WeakMap<SeriesMapping, ResolvedSeries[]>>();
const datasetPoints = new WeakMap<Dataset, Map<string, { group?: string; points: XYPoint[] }[]>>();

export function resolveSeries(mapping: SeriesMapping, datasets: Dataset[]): ResolvedSeries[] {
  const ds = datasets.find((d) => d.id === mapping.datasetId);
  if (!ds) return [];
  let resolved = resolvedDatasets.get(ds);
  if (!resolved) {
    resolved = new WeakMap();
    resolvedDatasets.set(ds, resolved);
  }
  const existing = resolved.get(mapping);
  if (existing) return existing;
  const { xCol, yCol, errCol, groupCol, sizeCol } = mapping;
  const key = JSON.stringify([xCol, yCol, errCol, groupCol, sizeCol]);
  let data = datasetPoints.get(ds);
  if (!data) {
    data = new Map();
    datasetPoints.set(ds, data);
  }
  let groups = data.get(key);
  if (!groups) {
    groups = resolveDataset(mapping, ds);
    data.set(key, groups);
    const oldest = data.keys().next().value;
    if (data.size > 12 && oldest !== undefined) data.delete(oldest);
  }
  const series = groups.map(({ group, points }) => ({
    mapping, points, xColumn: ds.columns[xCol],
    sid: group === undefined ? `m:${mapping.id}` : `m:${mapping.id}:${group}`,
    name: group ?? (mapping.name || ds.columns[yCol] || 'Series'),
  }));
  resolved.set(mapping, series);
  return series;
}

function resolveDataset(mapping: SeriesMapping, ds: Dataset) {
  const sourceRows = viewSourceRows(ds);
  const indexed = ds.rows
    .map((r, idx) => ({ r, idx }));
  const mk = (rs: typeof indexed, group?: string) => ({
    group,
    points: rs
      .map(({ r, idx }) => {
        const x = mapping.xCol >= 0 ? r[mapping.xCol] : idx + 1;
        const y = r[mapping.yCol];
        if (x == null || (typeof x === 'number' && !Number.isFinite(x)) ||
            typeof y !== 'number' || !Number.isFinite(y)) return null;
        const p: XYPoint = { x, y, ri: idx };
        if (sourceRows) p.sourceRow = sourceRows[idx];
        if (mapping.errCol >= 0 && typeof r[mapping.errCol] === 'number') {
          p.err = r[mapping.errCol] as number;
        }
        if (mapping.sizeCol >= 0 && typeof r[mapping.sizeCol] === 'number') {
          p.size = r[mapping.sizeCol] as number;
        }
        return p;
      })
      .filter((p): p is XYPoint => p !== null),
  });
  if (mapping.groupCol >= 0) {
    const groups = new Map<string, typeof indexed>();
    for (const item of indexed) {
      const g = String(item.r[mapping.groupCol] ?? '—');
      if (!groups.has(g)) groups.set(g, []);
      groups.get(g)!.push(item);
    }
    return [...groups.entries()].map(([g, rs]) => mk(rs, g)).filter((group) => group.points.length);
  }
  return [mk(indexed)];
}

export function hasCategoricalX(series: ResolvedSeries[]): boolean {
  return series.some((item) => item.points.some((point) => typeof point.x === 'string'));
}

export function isCurveVisible({ mapping, name }: ResolvedSeries): boolean {
  return mapping.groupCol >= 0 ? !mapping.hiddenGroups?.includes(name) : !mapping.hidden;
}

export function supportsTrendline(type: ChartConfig['type']): boolean {
  return type === 'line' || type === 'scatter' || type === 'area';
}

export function resolveChartSeries(chart: Pick<ChartConfig, 'type' | 'series' | 'spectralAxis'>, datasets: Dataset[]): ResolvedSeries[] {
  const spectral = supportsTrendline(chart.type) ? chart.spectralAxis : undefined;
  return chart.series.flatMap((mapping) => {
    const series = resolveSeries(mapping, datasets);
    if (!spectral) return series;
    const column = datasets.find(({ id }) => id === mapping.datasetId)?.columns[mapping.xCol];
    if (!column || !compatibleSpectralColumn(column, spectral.direction)) return [];
    return series.map((item) => convertSpectralSeries(item, spectral.density));
  });
}

const spectralPointStats = new WeakMap<XYPoint[], { positive: boolean; skipped: number }>();

function spectralStats(points: XYPoint[]) {
  const cached = spectralPointStats.get(points);
  if (cached) return cached;
  const skipped = points.reduce((count, { x }) => count + Number(typeof x !== 'number' || x <= 0), 0);
  const stats = { positive: skipped < points.length, skipped };
  spectralPointStats.set(points, stats);
  return stats;
}

export function spectralAxisOptions(chart: ChartConfig, datasets: Dataset[]) {
  const directions: SpectralAxisDirection[] = [];
  const active = chart.spectralAxis;
  let preferred: SpectralAxisPreference | undefined = active;
  let skipped = 0;
  if (!supportsTrendline(chart.type) || !chart.series.length) return { directions, preferred, skipped };

  const sourceLabel = active?.originalX.label ?? chart.xAxis.label;
  const ids = new Set(chart.series.map(({ datasetId }) => datasetId));
  const views = datasets.filter(({ id }) => ids.has(id)).map(datasetView);
  const sources = chart.series.map((mapping) => {
    const column = views.find(({ id }) => id === mapping.datasetId)?.columns[mapping.xCol];
    const groups = resolveSeries(mapping, views).map(({ points }) => spectralStats(points));
    skipped += groups.reduce((count, stats) => count + stats.skipped, 0);
    return { column, positive: groups.some((stats) => stats.positive) };
  });
  for (const direction of spectralDirections) {
    if (compatibleSpectralColumn(sourceLabel, direction) && sources.every(({ column, positive }) =>
      column && positive && compatibleSpectralColumn(column, direction))) directions.push(direction);
  }
  if (!preferred) {
    const saved = chart.spectralAxisPreference;
    if (saved && directions.includes(saved.direction)) preferred = saved;
    else if (directions.length === 1) preferred = { direction: directions[0], density: false };
  }
  return { directions, preferred, skipped };
}
