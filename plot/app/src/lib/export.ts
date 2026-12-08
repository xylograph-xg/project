import { chartSvgRenderers } from './chartSvg';
import { saveAs } from 'file-saver';
import type { Annotation, ProjectFile, SeriesMapping } from '../types';
import { validPlateauPoints } from './autoStart';
import { maxSpectrumPeaks, spectrumBaselines, spectrumShapes, validSpectrumParameters } from './spectrum';
import { spectralDirections } from './spectralAxis';
import type { AxisConfig, SpectrumFitConfig } from '../types';

const SVG_NS = 'http://www.w3.org/2000/svg';

/**
 * Compose the on-screen figure (ECharts SVG panels + annotation overlay SVG)
 * into a single standalone SVG document.
 */
export function composeFigureSvg(figureEl: HTMLElement, withResiduals = true): SVGSVGElement {
  const rootRect = figureEl.getBoundingClientRect();
  // The on-screen figure may be CSS-scaled (zoom); offsetWidth is the unscaled size.
  const scale = rootRect.width / figureEl.offsetWidth || 1;
  const W = Math.round(figureEl.offsetWidth);
  const main = figureEl.querySelector<HTMLElement>('[data-figure-main]');
  const H = Math.round(withResiduals ? figureEl.offsetHeight : (main?.offsetHeight ?? figureEl.offsetHeight));

  const out = document.createElementNS(SVG_NS, 'svg');
  out.setAttribute('xmlns', SVG_NS);
  out.setAttribute('width', String(W));
  out.setAttribute('height', String(H));
  out.setAttribute('viewBox', `0 0 ${W} ${H}`);
  const accent = getComputedStyle(figureEl).getPropertyValue('--color-accent').trim();
  if (accent) out.style.setProperty('--color-accent', accent);

  const bg = document.createElementNS(SVG_NS, 'rect');
  bg.setAttribute('width', String(W));
  bg.setAttribute('height', String(H));
  bg.setAttribute('fill', '#ffffff');
  out.appendChild(bg);

  const append = (svg: SVGSVGElement, anchor: Element = svg) => {
    const r = anchor.getBoundingClientRect();
    const g = document.createElementNS(SVG_NS, 'g');
    g.setAttribute(
      'transform',
      `translate(${(r.left - rootRect.left) / scale}, ${(r.top - rootRect.top) / scale})`,
    );
    for (const attribute of ['font-family', 'font-size', 'fill', 'stroke']) {
      const value = svg.getAttribute(attribute);
      if (value !== null) g.setAttribute(attribute, value);
    }
    for (const child of Array.from(svg.childNodes)) {
      g.appendChild(child.cloneNode(true));
    }
    out.appendChild(g);
  };

  for (const panel of figureEl.querySelectorAll<HTMLElement>('[data-chart-panel]')) {
    const render = chartSvgRenderers.get(panel);
    if (render) append(render(), panel);
  }
  figureEl
    .querySelectorAll<SVGSVGElement>('svg[data-overlay]')
    .forEach((svg) => append(svg));
  if (withResiduals) {
    figureEl.querySelectorAll<SVGSVGElement>('svg[data-fit-residuals]').forEach((svg) => append(svg));
  }

  out.querySelectorAll('[data-export-ignore]').forEach((el) => el.remove());
  // strip interactive-only attributes
  out.querySelectorAll('[cursor]').forEach((el) => el.removeAttribute('cursor'));
  return out;
}

function svgToString(svg: SVGSVGElement): string {
  return `<?xml version="1.0" encoding="UTF-8"?>\n${new XMLSerializer().serializeToString(svg)}`;
}

// The canvas encoder controls pixel dimensions but can omit pHYs or report 96 dpi.
// Splice just the metadata, leaving the compressed image data untouched.
export async function withPngDpi(png: Blob, dpi: number): Promise<Blob> {
  const chunk = new Uint8Array(21); // length + type + 9 bytes of pHYs data + CRC
  const view = new DataView(chunk.buffer);
  view.setUint32(0, 9);
  chunk.set([0x70, 0x48, 0x59, 0x73], 4); // pHYs
  const pixelsPerMeter = Math.round(dpi / 0.0254);
  view.setUint32(8, pixelsPerMeter);
  view.setUint32(12, pixelsPerMeter);
  chunk[16] = 1; // physical unit is the metre
  let crc = 0xffffffff;
  for (const byte of chunk.subarray(4, 17)) {
    crc ^= byte;
    for (let bit = 0; bit < 8; bit++) crc = (crc >>> 1) ^ ((crc & 1) ? 0xedb88320 : 0);
  }
  view.setUint32(17, ~crc);

  // pHYs precedes IDAT. Read only chunk headers even for large publication images.
  for (let offset = 8; offset + 12 <= png.size;) {
    const header = new DataView(await png.slice(offset, offset + 8).arrayBuffer());
    const length = header.getUint32(0);
    const type = header.getUint32(4);
    const next = offset + 12 + length;
    if (next > png.size) break;
    if (type === 0x70485973 || type === 0x49444154) { // pHYs or IDAT
      const suffix = type === 0x70485973 ? next : offset;
      return new Blob([png.slice(0, offset), chunk, png.slice(suffix)], { type: 'image/png' });
    }
    offset = next;
  }
  throw new Error('Invalid canvas PNG');
}

async function figurePng(svg: SVGSVGElement, dpi: number): Promise<Blob> {
  const W = Number(svg.getAttribute('width'));
  const H = Number(svg.getAttribute('height'));
  const scale = dpi / 96;

  const url = URL.createObjectURL(
    new Blob([svgToString(svg)], { type: 'image/svg+xml;charset=utf-8' }),
  );
  try {
    const img = new Image();
    await new Promise<void>((resolve, reject) => {
      img.onload = () => resolve();
      img.onerror = () => reject(new Error('Failed to rasterize SVG'));
      img.src = url;
    });
    const canvas = document.createElement('canvas');
    canvas.width = Math.round(W * scale);
    canvas.height = Math.round(H * scale);
    const ctx = canvas.getContext('2d')!;
    ctx.fillStyle = '#ffffff';
    ctx.fillRect(0, 0, canvas.width, canvas.height);
    ctx.drawImage(img, 0, 0, canvas.width, canvas.height);
    const blob = await new Promise<Blob>((resolve, reject) =>
      canvas.toBlob((blob) => blob ? resolve(blob) : reject(new Error('Failed to encode PNG')), 'image/png'),
    );
    return withPngDpi(blob, dpi);
  } finally {
    URL.revokeObjectURL(url);
  }
}

async function waitForFits(figure: HTMLElement) {
  if (!figure.querySelector('[data-fit-pending]')) return;
  await new Promise<void>((resolve, reject) => {
    const timer = setTimeout(() => {
      observer.disconnect();
      reject(new Error('Timed out while waiting for fits'));
    }, 30_000);
    const observer = new MutationObserver(() => {
      if (figure.querySelector('[data-fit-pending]')) return;
      clearTimeout(timer);
      observer.disconnect();
      requestAnimationFrame(() => resolve());
    });
    observer.observe(figure, { subtree: true, childList: true, attributes: true, attributeFilter: ['data-fit-pending'] });
  });
}

export async function downloadFigure(figureEl: HTMLElement, filename: string, dpi: number) {
  await waitForFits(figureEl);
  const figures = [{ svg: composeFigureSvg(figureEl, false), name: filename }];
  if (figureEl.querySelector('svg[data-fit-residuals]')) {
    figures.push({ svg: composeFigureSvg(figureEl), name: `${filename}-residuals` });
  }
  const files: { blob: Blob; name: string }[] = [];
  for (const { svg, name } of figures) {
    files.push({ blob: await figurePng(svg, dpi), name: `${name}.png` });
  }
  for (const { blob, name } of files) saveAs(blob, name);
}

export function saveProjectFile(project: ProjectFile) {
  const blob = new Blob([JSON.stringify(project, null, 2)], {
    type: 'application/json;charset=utf-8',
  });
  saveAs(blob, 'sciplot-project.json');
}

export async function readProjectFile(file: File): Promise<ProjectFile> {
  return parseProject(await file.text());
}

const record = (value: unknown): value is Record<string, unknown> =>
  value !== null && typeof value === 'object' && !Array.isArray(value);

function stringList(value: unknown): value is string[] {
  return Array.isArray(value) && value.every((item) => typeof item === 'string');
}

// Older files omit many settings. Validate supplied values before migrateChart fills the rest.
function scalarFields(value: unknown, strings: string[] = [], numbers: string[] = [], flags: string[] = []) {
  return record(value) &&
    strings.every((key) => value[key] === undefined || typeof value[key] === 'string') &&
    numbers.every((key) => value[key] === undefined || Number.isFinite(value[key])) &&
    flags.every((key) => value[key] === undefined || typeof value[key] === 'boolean');
}

function validAnnotations(items?: Annotation[]) {
  return items === undefined || (Array.isArray(items) && items.every((item) =>
    item && typeof item.id === 'string' && typeof item.text === 'string' &&
    ['arrow', 'line', 'rect', 'ellipse', 'text', 'sig', 'pen'].includes(item.kind) &&
    Array.isArray(item.points) && item.points.every(Number.isFinite) &&
    (item.kind === 'pen' ? item.points.length >= 2 && item.points.length % 2 === 0 :
      item.points.length === (item.kind === 'text' ? 2 : 4)) &&
    item.style && typeof item.style.stroke === 'string' && typeof item.style.fill === 'string' &&
    Number.isFinite(item.style.fontSize) && Number.isFinite(item.style.strokeWidth) && typeof item.style.dash === 'boolean'));
}

function validSeries(series: SeriesMapping) {
  return scalarFields(series, ['id', 'datasetId', 'name', 'color', 'lineStyle', 'symbol', 'trendline', 'normalization',
    'errorDisplay'], ['opacity'], ['hidden', 'y2']) &&
    [series.xCol, series.yCol, series.groupCol, series.sizeCol, series.errCol].every((col) =>
      col === undefined || (Number.isSafeInteger(col) && col >= -1)) &&
    (series.hiddenGroups === undefined || stringList(series.hiddenGroups)) &&
    (series.trendlines === undefined || stringList(series.trendlines));
}

export function parseProject(text: string): ProjectFile {
  const data = JSON.parse(text) as ProjectFile;
  if (data?.app !== 'sciplot' || ![1, 2, 3].includes(data.version) ||
      !Array.isArray(data.datasets) || !Array.isArray(data.charts)) {
    throw new Error('Unsupported SciPlot project file');
  }
  if (!scalarFields(data, ['activeChartId'], ['figureWidthMm', 'figureHeightMm']) ||
      (data.figureView !== undefined && data.figureView !== 'single' && data.figureView !== 'layout')) {
    throw new Error('Invalid project settings');
  }
  if (!validAnnotations(data.annotations) || !validAnnotations(data.canvasAnnotations)) {
    throw new Error('Invalid annotations');
  }
  const layout = data.layout;
  if (layout !== undefined && (!layout || !Number.isSafeInteger(layout.rows) || layout.rows < 1 ||
      !Number.isSafeInteger(layout.cols) || layout.cols < 1 ||
      (layout.showPanelLabels !== undefined && typeof layout.showPanelLabels !== 'boolean'))) {
    throw new Error('Invalid figure layout');
  }
  for (const chart of data.charts) {
    if (!scalarFields(chart, ['id', 'title', 'subtitle'], ['overlayIndex'],
      ['showPeakPositions', 'showSpectrumSettings', 'showSpectrumComponents', 'showMljComponents']) ||
        (chart.fileDatasetId != null && typeof chart.fileDatasetId !== 'string') ||
        (chart.type !== undefined && !['line', 'scatter', 'bar', 'barh', 'area', 'pie', 'box', 'violin',
          'histogram', 'density', 'heatmap', 'correlation', 'radar', 'polar'].includes(chart.type)) ||
        (chart.series !== undefined && (!Array.isArray(chart.series) || !chart.series.every(validSeries))) ||
        !validAnnotations(chart.annotations)) {
      throw new Error('Invalid chart');
    }
    for (const axis of [chart.xAxis, chart.yAxis, chart.y2Axis]) {
      if (axis !== undefined && !scalarFields(axis, ['label', 'min', 'max', 'scale', 'tickFormat'],
        ['labelRotate'], ['includeZero', 'showGrid', 'tickInside'])) throw new Error('Invalid chart axis');
    }
    if (chart.style !== undefined && (!scalarFields(chart.style, ['theme', 'fontFamily', 'palette', 'legendPosition'],
      ['fontSize', 'titleSize', 'lineWidth', 'symbolSize', 'barGap', 'barBorderRadius', 'histogramBins', 'pieDonut'],
      ['showSymbols', 'smooth', 'step', 'showLegend', 'stack', 'percentStack', 'pieShowLabels', 'showDataLabels', 'boxShowPoints']) ||
      (chart.style.histogramBins !== undefined && (!Number.isSafeInteger(chart.style.histogramBins) || chart.style.histogramBins < 1)))) {
      throw new Error('Invalid chart style');
    }
    const legacy = chart as typeof chart & { spectrumFit?: SpectrumFitConfig };
    const fits = chart.spectrumFits ?? (legacy.spectrumFit ? [legacy.spectrumFit] : []);
    if (!Array.isArray(fits) || fits.some((fit) => !fit || typeof fit.seriesId !== 'string' || (fit.group !== undefined && typeof fit.group !== 'string') ||
        (fit.baseline !== undefined && !spectrumBaselines.includes(fit.baseline)) ||
        (fit.selectedRows !== undefined && (!Array.isArray(fit.selectedRows) || fit.selectedRows.some((row) => !Number.isSafeInteger(row) || row < 0))) ||
        !spectrumShapes.includes(fit.shape) || !Number.isInteger(fit.count) || fit.count < 1 || fit.count > maxSpectrumPeaks ||
        (fit.centers !== undefined && (!Array.isArray(fit.centers) ||
          fit.centers.length !== fit.count || !fit.centers.every(Number.isFinite))) ||
        (fit.adjustments !== undefined && (!fit.adjustments || typeof fit.adjustments !== 'object' ||
          Array.isArray(fit.adjustments) || Object.values(fit.adjustments).some((value) =>
            !validSpectrumParameters(fit.shape, fit.count, value)))))) {
      throw new Error('Invalid spectrum fit');
    }
    if (legacy.spectrumFit !== undefined) {
      chart.spectrumFits = fits;
      delete legacy.spectrumFit;
    }
    const spectral = chart.spectralAxis;
    const validAxis = (axis?: Pick<AxisConfig, 'label' | 'min' | 'max'>) =>
      axis && [axis.label, axis.min, axis.max].every((value) => typeof value === 'string');
    if (spectral && (!spectralDirections.includes(spectral.direction) || typeof spectral.density !== 'boolean' ||
      !validAxis(spectral.originalX) || (spectral.originalY && !validAxis(spectral.originalY)) ||
      (spectral.originalY2 && !validAxis(spectral.originalY2)))) {
      throw new Error('Invalid spectral axis conversion');
    }
    const preference = chart.spectralAxisPreference;
    if (preference && (!spectralDirections.includes(preference.direction) || typeof preference.density !== 'boolean')) {
      throw new Error('Invalid spectral axis preference');
    }
  }
  for (const dataset of data.datasets) {
    if (!dataset || typeof dataset.id !== 'string' || typeof dataset.name !== 'string' ||
        !stringList(dataset.columns) || !Array.isArray(dataset.rows) || dataset.rows.some((row) =>
          !Array.isArray(row) || row.some((cell) => cell !== null && typeof cell !== 'string' && !Number.isFinite(cell))) ||
        (dataset.textColumns !== undefined && (!Array.isArray(dataset.textColumns) ||
          dataset.textColumns.some((index) => !Number.isSafeInteger(index) || index < 0 || index >= dataset.columns.length))) ||
        (dataset.source !== undefined && (!dataset.source || typeof dataset.source.root !== 'string' ||
          typeof dataset.source.fileId !== 'string' || !scalarFields(dataset.source, ['sheet'], [], ['firstRowHeader']))) ||
        (dataset.rowFilter !== undefined && !scalarFields(dataset.rowFilter))) {
      throw new Error('Invalid dataset');
    }
    const { first, last, condition, autoStart } = dataset.rowFilter ?? {};
    for (const bound of [first, last]) {
      if (bound !== undefined && (!Number.isSafeInteger(bound) || bound < 1)) {
        throw new Error('Invalid row bounds');
      }
    }
    if (condition !== undefined && (!condition || !Number.isInteger(condition.column) || condition.column < 0 ||
        condition.column >= dataset.columns.length ||
        !['equals', 'contains', 'gte', 'lte', 'empty'].includes(condition.operator) ||
        typeof condition.value !== 'string')) {
      throw new Error('Invalid row condition');
    }
    if (autoStart !== undefined && (!autoStart || first === undefined || !Number.isInteger(autoStart.column) || autoStart.column < 0 ||
        autoStart.column >= dataset.columns.length || !validPlateauPoints(autoStart.plateauPoints) ||
        (autoStart.mode !== undefined && autoStart.mode !== 'drop' && autoStart.mode !== 'rise'))) {
      throw new Error('Invalid detected start row');
    }
  }
  return data;
}
