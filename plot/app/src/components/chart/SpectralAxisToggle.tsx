import { useMemo } from 'react';
import { useTranslation } from 'react-i18next';
import type { ChartConfig, SpectralAxisDirection } from '../../types';
import { useStore } from '../../store/useStore';
import { spectralAxisPatch, spectralOutputUnit } from '../../lib/spectralAxis';
import { spectralAxisOptions } from '../../lib/xySeries';

export function SpectralAxisToggle({ chart }: { chart?: ChartConfig }) {
  const { t } = useTranslation();
  const datasets = useStore((state) => state.datasets);
  const options = useMemo(() => chart && spectralAxisOptions(chart, datasets), [chart, datasets]);
  if (!chart || !options) return null;
  const { preferred, directions } = options;
  const apply = (direction?: SpectralAxisDirection) => useStore.getState().updateChart(chart.id,
    spectralAxisPatch(chart, direction, preferred?.density, direction ? t(`spectralAxis.labels.${direction}`) : ''));

  if (!preferred) {
    if (!directions.length) return null;
    return (
      <select className="btn shrink-0 !py-1 text-[11px]" aria-label={t('spectralAxis.quickSwitch')} value=""
        onChange={(event) => {
          const direction = directions.find((item) => item === event.target.value);
          if (direction) apply(direction);
        }}>
        <option disabled value="">nm ↔ eV</option>
        {directions.map((direction) => <option key={direction} value={direction}>
          {t(`spectralAxis.directions.${direction}`)}
        </option>)}
      </select>
    );
  }

  const output = spectralOutputUnit(preferred.direction);
  const input = output === 'eV' ? 'nm' : 'eV';
  const shown = chart.spectralAxis ? output : input;
  const next = chart.spectralAxis ? input : output;
  return (
    <button type="button" aria-label={t('spectralAxis.switchTo', { unit: next })}
      title={t('spectralAxis.switchTo', { unit: next })}
      className="btn shrink-0 whitespace-nowrap !py-1 text-[11px]"
      onClick={() => apply(chart.spectralAxis ? undefined : preferred.direction)}>
      {shown} → {next}
    </button>
  );
}
