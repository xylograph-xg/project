import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import type { ChartConfig, Dataset, SpectralAxisDirection } from '../../types';
import { useStore } from '../../store/useStore';
import { spectralAxisPatch } from '../../lib/spectralAxis';
import { spectralAxisOptions } from '../../lib/xySeries';

export function SpectralAxisSettings({ chart, datasets }: { chart: ChartConfig; datasets: Dataset[] }) {
  const { t } = useTranslation();
  const { directions, preferred, skipped } = useMemo(() => spectralAxisOptions(chart, datasets), [chart, datasets]);
  const active = chart.spectralAxis;
  if (!directions.length && !active) return null;
  const apply = (direction?: SpectralAxisDirection, density = false) => useStore.getState().updateChart(chart.id,
    spectralAxisPatch(chart, direction, density, direction ? t(`spectralAxis.labels.${direction}`) : ''));

  const setDensity = (density: boolean) => {
    if (active) apply(active.direction, density);
    else if (preferred) useStore.getState().updateChart(chart.id, {
      spectralAxisPreference: { direction: preferred.direction, density },
    });
  };

  return (
    <details className="space-y-1.5">
      <summary className="cursor-pointer text-[11px] text-(--text-2)">{t('spectralAxis.mode')}</summary>
      <select className="input" aria-label={t('spectralAxis.mode')} value={active?.direction ?? ''}
        onChange={(event) => {
          const direction = directions.find((item) => item === event.target.value);
          apply(direction, preferred?.direction === direction && preferred?.density);
        }}>
        <option value="">{t('spectralAxis.original')}</option>
        {active && !directions.includes(active.direction) &&
          <option value={active.direction} disabled>{t(`spectralAxis.directions.${active.direction}`)}</option>}
        {directions.map((direction) => <option key={direction} value={direction}>
          {t(`spectralAxis.directions.${direction}`)}
        </option>)}
      </select>
      {preferred && (
        <>
          <label className="flex items-center gap-1.5 text-xs">
            <input type="checkbox" checked={preferred.density}
              onChange={(event) => setDensity(event.target.checked)} />
            {t('spectralAxis.convertDensity')}
          </label>
          <p className="text-[11px] text-(--text-2)">{t(preferred.density ? 'spectralAxis.densityHint' : 'spectralAxis.axisOnlyHint')}</p>
          {active && skipped > 0 && <p className="text-[11px] text-(--text-2)">{t('spectralAxis.skipped', { count: skipped })}</p>}
        </>
      )}
    </details>
  );
}
