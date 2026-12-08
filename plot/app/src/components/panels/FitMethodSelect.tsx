import { useState } from 'react';
import { useTranslation } from 'react-i18next';
import { fitGroups, fitModels } from '../../lib/fitModels';
import { isTrendline, trendlineLabel } from '../../lib/trendlineSelection';
import type { ActiveTrendlineKind, FitModelKind } from '../../types';

const models = Object.keys(fitModels) as FitModelKind[];

const curveFavorites = ['linear', 'exponentialDecay', 'doubleExponentialDecay'] as const;
const spectrumFavorites = ['mljSingle', 'mljDouble'] as const;

export function FitMethodSelect({ label, active, mixed = [], onToggle, spectral = false, disabled = false }: {
  label: string;
  active: ActiveTrendlineKind[];
  onToggle(kind: ActiveTrendlineKind): void;
  mixed?: ActiveTrendlineKind[];
  spectral?: boolean;
  disabled?: boolean;
}) {
  const { t } = useTranslation();
  const favorites: readonly ActiveTrendlineKind[] = spectral ? spectrumFavorites : curveFavorites;
  const [retained, setRetained] = useState<ActiveTrendlineKind[]>(() => active.filter((kind) => !favorites.includes(kind)));
  const buttons = [...new Set([...favorites, ...retained, ...active, ...mixed])];
  const extraModels = models.filter((model) => !buttons.includes(model));
  const movingAvailable = !buttons.includes('movingAverage');
  const toggle = (kind: ActiveTrendlineKind) => {
    const next = [...new Set([...retained, ...active, kind])].filter((method) => !favorites.includes(method));
    setRetained(next);
    onToggle(kind);
  };
  return (
    <div role="group" aria-label={label} className="space-y-1.5">
      <div className="flex items-start gap-1">
        <div className="flex min-h-7 min-w-0 flex-1 flex-wrap items-center gap-1">
          {buttons.map((kind) => {
            const name = t(trendlineLabel(kind));
            return (
              <button key={kind} type="button" disabled={disabled} aria-pressed={mixed.includes(kind) ? 'mixed' : active.includes(kind)}
                aria-label={name} title={mixed.includes(kind) ? t('quick.mixedModel', { name }) : name} onClick={() => toggle(kind)}
                className="btn max-w-full !px-1.5 text-(--text-3) aria-[pressed=true]:!border-accent aria-[pressed=true]:!text-accent aria-[pressed=mixed]:border-dashed aria-[pressed=mixed]:!border-accent disabled:opacity-50">
                {favorites.includes(kind) ? t(`quick.fitShort.${kind}`) : name}
              </button>
            );
          })}
        </div>
        <select className="btn w-14 shrink-0 !px-1" aria-label={t('quick.moreFits')}
          disabled={disabled || (!extraModels.length && !movingAvailable)} value="" onChange={(event) => {
            const kind = event.target.value;
            if (isTrendline(kind)) toggle(kind);
          }}>
          <option value="" disabled>{t('quick.more')}</option>
          {fitGroups.map((group) => {
            const options = extraModels.filter((model) => fitModels[model].group === group);
            return options.length ? <optgroup key={group} label={t(`fit.groups.${group}`)}>
              {options.map((model) => <option key={model} value={model}>{t(trendlineLabel(model))}</option>)}
            </optgroup> : null;
          })}
          {movingAvailable && <optgroup label={t('fit.groups.smoothing')}>
            <option value="movingAverage">{t(trendlineLabel('movingAverage'))}</option>
          </optgroup>}
        </select>
      </div>
    </div>
  );
}
