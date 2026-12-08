import { expect, it } from 'vitest';
import { useStore } from '../store/useStore';
import { readProjectFile } from './export';

const dataset = { id: 'd', name: 'Signal', columns: ['X', 'Y'], rows: [[1, 2], [2, null], [3, 'off']] };
const chart = { id: 'c', title: 'Signal', series: [{ datasetId: 'd', xCol: 0, yCol: 1 }] };
const project = { app: 'sciplot', version: 1, datasets: [dataset], charts: [chart] };
const label = { id: 'a', kind: 'text', points: [0.3, 0.6], text: 'A',
  style: { fill: 'none', stroke: '#123456', strokeWidth: 1, fontSize: 12, dash: false } };

async function openFile(contents: unknown) {
  const file = new File([JSON.stringify(contents)], 'example.sciplot.json');
  useStore.getState().loadProject(await readProjectFile(file));
}

it.each([1, 2, 3])('opens a v%i project with omitted layout and annotation lists', async (version) => {
  await openFile({ ...project, version });
  const state = useStore.getState();
  expect(state.layout).toEqual({ rows: 1, cols: 1, showPanelLabels: true });
  expect(state.annotations).toEqual([]);
  expect(state.canvasAnnotations).toEqual([]);
  expect(state.activeDatasetId).toBe(dataset.id);
  expect(state.charts[0]).toMatchObject({ type: 'line', xAxis: { min: '' }, series: [{ datasetId: 'd', errCol: -1 }] });
});

it('retains saved layout, annotation layers and source rows on round trip', async () => {
  const layout = { rows: 2, cols: 1, showPanelLabels: false };
  await openFile({ ...project, version: 3, layout, annotations: [label], canvasAnnotations: [label],
    charts: [{ ...chart, annotations: [label] }, { ...chart, id: 'other' }] });
  const saved = useStore.getState().serializeProject();
  expect(saved).toMatchObject({ layout, datasets: [dataset], annotations: [label], canvasAnnotations: [label] });
  await openFile(saved);
  expect(useStore.getState().charts[0].annotations).toEqual([label]);
});

it.each([
  { datasets: [{ ...dataset, columns: [false, 'Y'] }] },
  { datasets: [{ ...dataset, rows: [null] }] },
  { datasets: [{ ...dataset, rows: [[{ bad: true }]] }] },
  { datasets: [{ ...dataset, name: 1 }] },
  { charts: [3] },
  { charts: [{ ...chart, xAxis: { min: 1 } }] },
  { charts: [{ ...chart, series: [{ datasetId: [], hiddenGroups: 1 }] }] },
  { layout: { rows: 0, cols: -2 } },
  { annotations: [{ ...label, points: null }] },
  { canvasAnnotations: [{ ...label, style: null }] },
  { charts: [{ ...chart, annotations: [{ ...label, kind: 'rect', points: [0, 0] }] }] },
])('rejects malformed content before replacing the current project', async (invalid) => {
  await openFile(project);
  const before = useStore.getState();
  const history = useStore.temporal.getState();
  await expect(openFile({ ...project, ...invalid })).rejects.toThrow();
  expect(useStore.getState()).toBe(before);
  expect(useStore.temporal.getState()).toBe(history);
});
