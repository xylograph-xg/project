import { expect, it } from 'vitest';
import { datasetView } from '../lib/rowFilter';
import { calculateSpectrum } from '../lib/spectrum';
import { resolveChartSeries } from '../lib/xySeries';
import type { Dataset, SpectrumFitConfig } from '../types';
import { defaultChart, defaultSeries, useStore } from './useStore';

function openSpectra() {
  const dataset: Dataset = { id: 'source', name: 'PL', columns: ['Wavelength (nm)', 'Intensity'],
    rows: [520, 490, 510, 515, 505, 495, 500, 522, 511].map((x) => [x, Math.exp(-0.5 * ((x - 507) / 8) ** 2)]) };
  const other = { ...dataset, id: 'other' };
  const series = defaultSeries(dataset.id);
  const reference = defaultSeries(other.id);
  const fit: SpectrumFitConfig = { seriesId: series.id, shape: 'gaussian', baseline: 'zero', count: 1,
    selectedRows: [0, 1, 2, 4, 5, 6] };
  const chart = { ...defaultChart(), series: [series, reference],
    spectrumFits: [fit, { ...fit, seriesId: reference.id }, { ...fit, shape: 'voigt' as const, selectedRows: undefined }] };
  const copy = { ...defaultChart(), series: [series], spectrumFits: [fit] };
  useStore.getState().loadProject({ ...useStore.getState().serializeProject(), datasets: [dataset, other], charts: [chart, copy] });
  return dataset;
}

function fittedXs() {
  const { charts, datasets } = useStore.getState();
  return charts.map((chart) => {
    const [series] = resolveChartSeries(chart, datasets.map(datasetView));
    const result = calculateSpectrum(chart, series, chart.spectrumFits![0]);
    if ('error' in result) throw Error(result.error);
    return result.residuals.map(([x]) => x);
  });
}

it('keeps the same boxed measurements across sort, delete, undo and a condition filter', () => {
  const dataset = openSpectra();
  const store = useStore.getState();
  const original = [495, 500, 505, 510, 520];
  store.setRowFilter(dataset.id, { condition: { column: 0, operator: 'gte', value: '495' } });
  expect(fittedXs()).toEqual([original, original]);
  const unaffected = useStore.getState().charts[0].spectrumFits!.slice(1);
  store.sortByColumn(dataset.id, 0, true);
  expect(fittedXs()).toEqual([original, original]);
  store.deleteRow(dataset.id, 3); // 505 nm in the sorted source, including hidden rows
  const retained = [495, 500, 510, 520];
  expect(fittedXs()).toEqual([retained, retained]);
  expect(useStore.getState().charts[0].spectrumFits!.slice(1)).toEqual(unaffected);
  useStore.temporal.undo();
  expect(fittedXs()).toEqual([original, original]);
  useStore.temporal.undo();
  expect(fittedXs()).toEqual([original, original]);
  useStore.temporal.redo();
  useStore.temporal.redo();
  expect(fittedXs()).toEqual([retained, retained]);
});

it('reconciles boxed rows when the same file is reloaded after sorting or replacing measurements', () => {
  const dataset = openSpectra();
  const store = useStore.getState();
  store.sortByColumn(dataset.id, 0, false);
  const retained = [490, 495, 500, 510, 520];
  store.openLocalDataset({ ...dataset, rows: dataset.rows.filter(([x]) => x !== 505).map((row) => [...row]).reverse() });
  expect(fittedXs()).toEqual([retained, retained]);
  store.openLocalDataset({ ...dataset, rows: [[600, 1], [601, 2]] });
  expect(useStore.getState().charts.map((c) => c.spectrumFits![0].selectedRows)).toEqual([[], []]);
});
