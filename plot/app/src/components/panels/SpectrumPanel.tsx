import { useFitResults } from '../chart/useFitResults';
import { useMemo, useRef, useState } from 'react';
import { useTranslation } from 'react-i18next';
import type { ChartConfig, Dataset, SpectrumBaseline, SpectrumFitConfig, SpectrumParameters, SpectrumShape } from '../../types';
import { useStore } from '../../store/useStore';
import { datasetView } from '../../lib/rowFilter';
import { normalizedSeries } from '../../lib/normalization';
import { fitNumber, spectrumPositionNumber } from '../../lib/fitResultText';
import {
  activeSpectrumFits, isSpectrumTarget, maxSpectrumPeaks, spectrumBaselines, spectrumShapes,
  spectrumAdjustmentKey, spectrumExtraParameter, validSpectrumParameters, type SpectrumResult,
} from '../../lib/spectrum';
import { hc, mljFitAxis, spectralSeriesUnit, type SpectralUnit } from '../../lib/spectralAxis';
import { hasCategoricalX, isCurveVisible, resolveChartSeries, type ResolvedSeries } from '../../lib/xySeries';

function SpectrumSettings({ curve, fits, unit, selectedRows, onChange }: {
  curve: ResolvedSeries;
  selectedRows?: number[];
  fits: SpectrumFitConfig[];
  unit?: SpectralUnit;
  onChange: (fits: SpectrumFitConfig[]) => void;
}) {
  const { t } = useTranslation();
  const first = fits[0];
  const [defaults, setDefaults] = useState<Pick<SpectrumFitConfig, 'count' | 'baseline' | 'centers'>>({
    count: 2, baseline: 'zero',
  });
  const settings = first ?? defaults;
  const { count, baseline = 'linear' } = settings;
  const source = JSON.stringify([count, settings.centers]);
  const [draft, setDraft] = useState<{ source: string; values: string[] }>();
  const [invalid, setInvalid] = useState(false);
  const advanced = useRef<HTMLDetailsElement>(null);
  const fields = draft?.source === source ? draft.values
    : Array.from({ length: count }, (_, i) => settings.centers?.[i]?.toString() ?? '');

  const applyCenters = (commit: (centers?: number[]) => void) => {
    const centers = fields.some((text) => text.trim())
      ? fields.map((text) => text.trim() ? Number(text) : NaN) : undefined;
    if (centers && !centers.every(Number.isFinite)) {
      setInvalid(true);
      if (advanced.current) advanced.current.open = true;
      return;
    }
    setInvalid(false);
    setDraft(undefined);
    commit(centers);
  };

  const withCenters = (centers?: number[]) => fits.map((fit) =>
    fit.count === count && fit.centers?.length === centers?.length &&
    (centers?.every((value, i) => value === fit.centers?.[i]) ?? true)
      ? fit : { ...fit, count, centers, adjustments: undefined });

  const changeCount = (next: number) => {
    const resized = (centers?: number[]) => centers && centers.length >= next ? centers.slice(0, next) : undefined;
    setDraft(undefined);
    setInvalid(false);
    if (first) {
      onChange(fits.map((fit) => fit.count === next ? fit : {
        ...fit, count: next, centers: resized(fit.centers), adjustments: undefined,
      }));
    } else {
      setDefaults({ ...defaults, count: next, centers: resized(settings.centers) });
    }
  };
  const remove = (next: SpectrumFitConfig[]) => {
    if (!next.length) setDefaults({ count, baseline, centers: settings.centers });
    setDraft(undefined);
    setInvalid(false);
    onChange(next);
  };
  const toggle = (shape: SpectrumShape) => {
    if (fits.some((fit) => fit.shape === shape)) {
      remove(fits.filter((fit) => fit.shape !== shape));
      return;
    }
    applyCenters((centers) => onChange([...(draft?.source === source ? withCenters(centers) : fits), {
      seriesId: curve.mapping.id, group: curve.mapping.groupCol >= 0 ? curve.name : undefined,
      shape, baseline, count, centers, selectedRows: selectedRows ?? first?.selectedRows,
    }]));
  };
  const buttonClass = 'btn !px-1.5 aria-pressed:!border-accent aria-pressed:!text-accent aria-pressed:!bg-accent/10';

  return (
    <div className="space-y-2">
      <div>
        <div className="label">{t('spectrum.shape')}</div>
        <div role="group" aria-label={t('spectrum.shape')} className="flex flex-wrap gap-1">
          {spectrumShapes.map((shape) => (
            <button type="button" key={shape} className={buttonClass} title={t(`spectrum.shapes.${shape}`)}
              aria-label={t(`spectrum.shapes.${shape}`)}
              aria-pressed={fits.some((fit) => fit.shape === shape)} onClick={() => toggle(shape)}>
              {t(`spectrum.short.${shape}`)}
            </button>
          ))}
        </div>
      </div>
      <div className="flex items-center gap-2">
        <span className="shrink-0 text-[11px] font-medium text-(--text-2)">{t('spectrum.count')}</span>
        <div role="group" aria-label={t('spectrum.count')} className="flex flex-1 gap-1">
          {Array.from({ length: maxSpectrumPeaks }, (_, i) => i + 1).map((n) => (
            <button type="button" key={n} className={`${buttonClass} flex-1`}
              aria-pressed={first ? fits.every((fit) => fit.count === n) : count === n}
              onClick={() => { if (n !== count || fits.some((fit) => fit.count !== n)) changeCount(n); }}>{n}</button>
          ))}
        </div>
      </div>
      {selectedRows && <p className="text-[11px] text-(--text-2)">{t('spectrum.selectedRows', { count: selectedRows.length })}</p>}
      {!selectedRows && fits.some((fit) => fit.selectedRows) && (
        <button type="button" className="btn" onClick={() =>
          onChange(fits.map((fit) => fit.selectedRows ? { ...fit, selectedRows: undefined, adjustments: undefined } : fit))}>
          {t('spectrum.fullRange')}
        </button>
      )}
      <details ref={advanced}>
        <summary className="cursor-pointer text-[11px] font-medium text-(--text-2)">{t('spectrum.advanced')}</summary>
        <div className="mt-2 space-y-2">
          <label>
            <span className="label">{t('spectrum.baseline')}</span>
            <select className="input" aria-label={t('spectrum.baseline')} value={baseline} onChange={(event) => {
              const next = event.target.value as SpectrumBaseline;
              if (!first) setDefaults({ ...defaults, baseline: next });
              else onChange(fits.map((fit) => (fit.baseline ?? 'linear') === next ? fit : {
                ...fit, baseline: next, adjustments: undefined,
              }));
            }}>
              {spectrumBaselines.map((kind) => <option key={kind} value={kind}>{t(`spectrum.baselines.${kind}`)}</option>)}
            </select>
          </label>
          <form onSubmit={(event) => {
            event.preventDefault();
            applyCenters((centers) => {
              if (!first) setDefaults({ ...defaults, centers });
              else onChange(withCenters(centers));
            });
          }}>
            <fieldset>
              <legend className="label">{t('spectrum.centers')}{unit ? ` · ${unit}` : ''}</legend>
              <div className="grid grid-cols-2 gap-1.5">
                {fields.map((value, index) => (
                  <label key={index} className="flex items-center gap-1.5 text-[11px]">
                    <span aria-hidden="true">{index + 1}</span>
                    <input className="input min-w-0" inputMode="decimal" value={value} aria-invalid={invalid}
                      aria-label={t('spectrum.centerFor', { index: index + 1 })} placeholder={t('style.auto')}
                      onChange={(event) => {
                        setDraft({ source, values: fields.map((text, i) => i === index ? event.target.value : text) });
                        setInvalid(false);
                      }} />
                  </label>
                ))}
              </div>
            </fieldset>
            {invalid && <p role="alert" className="text-[11px] text-red-500">{t('spectrum.centersError')}</p>}
            {draft?.source === source && <button type="submit" className="btn mt-1.5">{t('spectrum.applyCenters')}</button>}
          </form>
          <p className="text-[11px] text-(--text-2)">{t('spectrum.selectHint')}</p>
          {fits.length > 1 && <button type="button" className="btn" onClick={() => remove([])}>{t('spectrum.clear')}</button>}
        </div>
      </details>
    </div>
  );
}

type SuccessfulSpectrum = Exclude<SpectrumResult, { error: string }>;

function LogNormalParameters({ result, baseline, unit }: {
  result: SuccessfulSpectrum;
  baseline?: SpectrumBaseline;
  unit?: SpectralUnit;
}) {
  const { t } = useTranslation();
  const xValue = (value: number) => `${spectrumPositionNumber(value, unit)}${unit ? ` ${unit}` : ''}`;
  return (
    <div className="space-y-1.5">
      <p className="font-mono">
        b₀ = {fitNumber(result.background.intercept, 4)}
        {(baseline ?? 'linear') === 'linear' && ` · b₁ = ${fitNumber(result.background.slope, 4)}`}
      </p>
      {result.peaks.map(({ center, height, fwhm, width, extra, shift }, index) => {
        const parameters = [
          [t('spectrum.logNormal.center'), xValue(center)],
          [t('spectrum.logNormal.shift'), shift === undefined ? '—' : xValue(shift)],
          [t('spectrum.logNormal.width'), xValue(width)],
          [t('spectrum.logNormal.skew'), fitNumber(extra ?? 0, 4)],
          [t('spectrum.logNormal.amplitude'), fitNumber(height, 4)],
          ['FWHM', xValue(fwhm)],
        ];
        return (
          <div key={index} className="space-y-1 border-t border-(--border) pt-1.5">
            <div className="font-medium">{t('spectrum.component', { index: index + 1 })}</div>
            <dl className="grid grid-cols-2 gap-x-2 gap-y-1">
              {parameters.map(([label, value]) => (
                <div key={label} className="min-w-0">
                  <dt className="text-(--text-3)">{label}</dt>
                  <dd className="wrap-anywhere font-mono">{value}</dd>
                </div>
              ))}
            </dl>
          </div>
        );
      })}
    </div>
  );
}

function SpectrumParameterEditor({ parameters, fit, unit, onApply }: {
  parameters: SpectrumParameters;
  fit: SpectrumFitConfig;
  unit?: SpectralUnit;
  onApply: (parameters: SpectrumParameters) => void;
}) {
  const { t } = useTranslation();
  const [invalid, setInvalid] = useState(false);
  const changed = useRef(new Set<string>());
  const baseline = fit.baseline ?? 'linear';
  const extra = spectrumExtraParameter(fit.shape);
  const mlj = parameters.mlj;
  const axisUnit = unit ? ` (${unit})` : '';
  const input = (name: string, label: string, value: number, position = false) => (
    <label className="min-w-0">
      <span className="label">{label}</span>
      <input name={name} inputMode="decimal" className="input min-w-0" title={String(value)}
        defaultValue={position ? spectrumPositionNumber(value, unit) : fitNumber(value, 4)}
        onChange={() => { changed.current.add(name); if (invalid) setInvalid(false); }} />
    </label>
  );
  return (
    <form className="space-y-2" onSubmit={(event) => {
      event.preventDefault();
      const form = new FormData(event.currentTarget);
      const value = (field: string, fitted: number) => {
        if (!changed.current.has(field)) return fitted;
        const text = String(form.get(field) ?? '').trim();
        return text ? Number(text) : NaN;
      };
      const next: SpectrumParameters = {
        mlj: mlj && {
          amplitude: value('amplitude', mlj.amplitude), origin: value('origin', mlj.origin), sigma: value('sigma', mlj.sigma),
          modes: mlj.modes.map((mode) => ({ energy: value('energy', mode.energy), strength: value('strength', mode.strength) })),
        },
        peaks: parameters.peaks.map((peak, index) => ({
          center: value(`center-${index}`, peak.center), width: value(`width-${index}`, peak.width),
          height: value(`height-${index}`, peak.height), extra: extra ? value(`extra-${index}`, peak.extra ?? 0) : undefined,
        })),
        background: { intercept: baseline === 'zero' ? 0 : value('intercept', parameters.background.intercept),
          slope: baseline === 'linear' ? value('slope', parameters.background.slope) : 0 },
      };
      if (!validSpectrumParameters(fit.shape, fit.count, next)) {
        setInvalid(true);
        return;
      }
      setInvalid(false);
      onApply(next);
    }}>
      {baseline !== 'zero' && <fieldset className="grid grid-cols-2 gap-1.5">
        <legend className="label">{t('spectrum.baseline')}</legend>
        {input('intercept', t('spectrum.parameters.intercept'), parameters.background.intercept)}
        {baseline === 'linear' && input('slope', t('spectrum.parameters.slope') + (mlj ? ' (/eV)' : ''), parameters.background.slope)}
      </fieldset>}
      {mlj && <fieldset className="grid grid-cols-2 gap-1.5">
        <legend className="label">{t('spectrum.shapes.mlj')}</legend>
        {input('amplitude', t('spectrum.mlj.amplitude'), mlj.amplitude)}
        {input('origin', t('spectrum.mlj.origin'), mlj.origin)}
        {input('sigma', t('spectrum.mlj.sigma'), mlj.sigma)}
        {mlj.modes[0] && <>
          {input('energy', t('spectrum.mlj.energy'), mlj.modes[0].energy)}
          {input('strength', t('spectrum.mlj.strength'), mlj.modes[0].strength)}
        </>}
      </fieldset>}
      {parameters.peaks.map((peak, index) => (
        <fieldset key={index} className="grid grid-cols-2 gap-1.5">
          <legend className="label">{t('spectrum.component', { index: index + 1 })}</legend>
          {input(`center-${index}`, t('spectrum.logNormal.center') + axisUnit, peak.center, true)}
          {input(`height-${index}`, t('spectrum.logNormal.amplitude'), peak.height)}
          {input(`width-${index}`, t(fit.shape === 'splitGaussian' ? 'spectrum.parameters.leftWidth' : 'spectrum.logNormal.width') +
            axisUnit, peak.width, true)}
          {extra && input(`extra-${index}`, t(`spectrum.parameters.${extra}`) + (extra === 'skew' ? '' : axisUnit),
            peak.extra ?? 0, extra !== 'skew')}
        </fieldset>
      ))}
      {invalid && <p role="alert" className="text-red-500">{t(mlj ? 'spectrum.mlj.invalid' : 'spectrum.errors.parameters')}</p>}
      <button type="submit" className="btn-primary !py-1">{t('spectrum.parameters.apply')}</button>
    </form>
  );
}

function SpectrumResultCard({ name, fit, result, unit, adjustmentKey, onAdjust }: {
  name: string;
  fit: SpectrumFitConfig;
  result?: SpectrumResult;
  unit?: SpectralUnit;
  adjustmentKey: string;
  onAdjust: (parameters?: SpectrumParameters) => void;
}) {
  const { t } = useTranslation();
  const [editing, setEditing] = useState(false);
  const adjusted = fit.adjustments?.[adjustmentKey];
  const success = result && !('error' in result) ? result : undefined;
  const editable = success ? { peaks: success.peaks, background: success.background, mlj: success.mlj?.values }
    : result ? adjusted : undefined;
  return (
    <div className="space-y-1.5 rounded border border-(--border) p-1.5 text-[11px] text-(--text-2)">
      <p role="status"><strong>{name}</strong> · {t(`spectrum.shapes.${fit.shape}`)}
        {success ? ` · R² = ${fitNumber(success.r2, 4)}` : ''}
        {adjusted && ` · ${t('spectrum.parameters.adjusted')}`}
      </p>
      {fit.selectedRows && <p>{t('spectrum.selectedRows', { count: fit.selectedRows.length })}</p>}
      {!result && <p role="status">{t('fit.calculating')}</p>}
      {result && 'error' in result && <p role="status">{t(result.error === 'mljEnergy' ? 'fit.mljEnergy' : `spectrum.errors.${result.error}`)}</p>}
      {success && (
        <>
          <p>{t('spectrum.resultHint', { count: success.count, baseline: t(`spectrum.baselines.${fit.baseline ?? 'linear'}`) })}</p>
          {success.mlj ? <ul className="space-y-0.5 font-mono">
            {success.mlj.components.map(({ center, label }) => <li key={label}>
              {label} · μ = {spectrumPositionNumber(center, 'eV')} eV
              {unit === 'nm' && center > 0 && ` (${spectrumPositionNumber(hc / center, 'nm')} nm)`}
            </li>)}
          </ul> : (
            <table className="w-full text-left">
              <thead>
                <tr>
                  <th>{t('spectrum.peak')}</th><th>{t('spectrum.center')}{unit ? ` (${unit})` : ''}</th>
                  <th>FWHM</th><th>{t('spectrum.height')}</th>
                </tr>
              </thead>
              <tbody className="font-mono">
                {success.peaks.map(({ center, height, fwhm }, index) => (
                  <tr key={index}>
                    <td>{index + 1}</td><td>{spectrumPositionNumber(center, unit)}</td>
                    <td>{spectrumPositionNumber(fwhm, unit)}</td><td>{fitNumber(height, 4)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
          {(success.mlj || fit.shape === 'logNormal') && <details>
            <summary className="cursor-pointer">{t('spectrum.parameters.title')}</summary>
            {success.mlj ? <dl className="mt-1 grid grid-cols-2 gap-1 font-mono">
              {success.mlj.parameters.map(({ symbol, value }) => <div key={symbol}>
                <dt className="inline">{symbol}</dt><dd className="inline"> = {fitNumber(value, 5)}</dd>
              </div>)}
            </dl> : <LogNormalParameters result={success} baseline={fit.baseline} unit={unit} />}
          </details>}
        </>
      )}
      <div className="flex flex-wrap gap-1.5">
        {editable && <button type="button" className="btn" aria-expanded={editing}
          onClick={() => setEditing(!editing)}>{t('spectrum.parameters.edit')}</button>}
        {adjusted && <button type="button" className="btn" onClick={() => { setEditing(false); onAdjust(); }}>
          {t('spectrum.parameters.reset')}
        </button>}
      </div>
      {editing && editable && <SpectrumParameterEditor key={JSON.stringify([editable.background, editable.mlj,
        editable.peaks.map(({ center, width, height, extra }) => [center, width, height, extra])])}
        parameters={editable} fit={fit} unit={unit} onApply={onAdjust} />}
    </div>
  );
}

export function SpectrumPanel({ chart, datasets }: { chart: ChartConfig; datasets: Dataset[] }) {
  const { t } = useTranslation();
  const updateChart = useStore((state) => state.updateChart);
  const selection = useStore((state) => state.dataSelection?.chartId === chart.id ? state.dataSelection : null);
  const open = chart.showSpectrumSettings ?? chart.showPeakPositions ?? false;
  const [target, setTarget] = useState<string>();
  const fits = activeSpectrumFits(chart);
  const displayUnit = (series: ResolvedSeries) => spectralSeriesUnit(chart, series.xColumn);
  const curves = useMemo(() => {
    if (!open) return [];
    const ids = new Set(chart.series.map(({ datasetId }) => datasetId));
    const views = datasets.filter(({ id }) => ids.has(id)).map(datasetView);
    const resolved = resolveChartSeries(chart, views).filter(isCurveVisible);
    return hasCategoricalX(resolved) ? [] : resolved.filter(({ points }) => points.length > 0);
  }, [chart, datasets, open]);
  const fitResults = useFitResults(chart, curves);
  const selected = curves.find(({ sid }) => sid === target) ??
    curves.find((curve) => fits.some((fit) => isSpectrumTarget(fit, curve))) ?? curves[0];
  const selectedFits = selected ? fits.filter((fit) => isSpectrumTarget(fit, selected)) : [];
  const selectedUnit = selected ? displayUnit(selected) : undefined;

  return (
    <section className="mx-3 my-2 space-y-2 rounded-lg border border-(--border) p-2.5">
      <div className="flex flex-wrap items-center justify-between gap-1">
        <button className="btn !px-1.5" aria-expanded={open}
          onClick={() => updateChart(chart.id, { showSpectrumSettings: !open })}>
          {t('spectrum.fit')} {open ? '−' : '+'}
        </button>
        <label className="flex items-center gap-1.5 text-[11px]">
          <input type="checkbox" checked={chart.showPeakPositions ?? false}
            onChange={(event) => updateChart(chart.id, { showPeakPositions: event.target.checked })} />
          {t('spectrum.markPeaks')}
        </label>
      </div>
      {open && (
        <div className="space-y-2">
          {curves.length !== 1 && <label>
            <span className="label">{t('spectrum.curve')}</span>
            <select className="input" aria-label={t('spectrum.curve')} value={selected?.sid ?? ''} disabled={!curves.length}
              onChange={(event) => setTarget(event.target.value)}>
              {!curves.length && <option value="">{t('spectrum.numericX')}</option>}
              {curves.map((curve) => (
                <option key={curve.sid} value={curve.sid}>{curve.name}
                  {curves.some((other) => other.sid !== curve.sid && other.name === curve.name)
                    ? ` · ${datasets.find(({ id }) => id === curve.mapping.datasetId)?.name ?? ''}` : ''}
                  {fits.some((fit) => isSpectrumTarget(fit, curve)) ? ' ✓' : ''}
                </option>
              ))}
            </select>
          </label>}
          {selected && <SpectrumSettings key={`${selected.sid}:${chart.spectralAxis?.direction ?? 'original'}`} curve={selected}
            fits={selectedFits} unit={selectedUnit} selectedRows={selection ? selection.rowsBySeries[selected.sid] ?? [] : undefined}
            onChange={(next) => {
              setTarget(selected.sid);
              updateChart(chart.id, { spectrumFits: [...fits.filter((fit) => !isSpectrumTarget(fit, selected)), ...next] });
            }} />}
          {fits.length > 0 && (
            <label className="flex items-center gap-1.5 text-[11px]">
              <input type="checkbox" checked={chart.showSpectrumComponents ?? fits.length === 1}
                onChange={(event) => updateChart(chart.id, { showSpectrumComponents: event.target.checked })} />
              {t('spectrum.showComponents')}
            </label>
          )}
          {selected && selectedFits.map((fit) => {
            const adjustmentKey = spectrumAdjustmentKey(chart, selected.mapping,
              fit.shape === 'mlj' ? mljFitAxis(chart, selected.xColumn) : undefined);
            return <SpectrumResultCard key={JSON.stringify([fit.seriesId, fit.group, fit.shape, adjustmentKey])}
              name={selected.name} fit={fit} unit={selectedUnit} adjustmentKey={adjustmentKey}
              result={fitResults.spectrum(normalizedSeries(selected), fit)}
              onAdjust={(parameters) => {
                const adjustments = { ...fit.adjustments };
                if (parameters) adjustments[adjustmentKey] = parameters;
                else delete adjustments[adjustmentKey];
                updateChart(chart.id, { spectrumFits: fits.map((item) => item === fit
                  ? { ...fit, adjustments: Object.keys(adjustments).length ? adjustments : undefined } : item) });
              }} />;
          })}
        </div>
      )}
    </section>
  );
}
