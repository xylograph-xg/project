import { createElement } from 'react';
import { useTranslation } from 'react-i18next';
import { useStore } from '../../store/useStore';
import { millimetersToPixels } from '../../lib/journals';
import { AnnotationLayer } from '../annotate/AnnotationLayer';
import { AnnotationToolbar } from '../annotate/AnnotationToolbar';

export const CANVAS_DOM_ID = 'sciplot-canvas';

export function FreeCanvas() {
  const { t } = useTranslation();
  const annotations = useStore((s) => s.canvasAnnotations);
  const figureWidthMm = useStore((s) => s.figureWidthMm);
  const figureHeightMm = useStore((s) => s.figureHeightMm);

  const W = millimetersToPixels(figureWidthMm);
  const H = millimetersToPixels(figureHeightMm);

  return (
    <div className="flex flex-col h-full min-w-0">
      <AnnotationToolbar />
      {createElement('visual-viewport', { width: W, height: H },
        <div
          id={CANVAS_DOM_ID}
          className="relative shadow-xl"
          style={{ width: W, height: H, background: '#ffffff' }}
        >
          <AnnotationLayer width={W} height={H} annotations={annotations} interactive />
        </div>,
        <div slot="overlay"
          className="absolute top-2 left-1/2 -translate-x-1/2 text-[11px] px-3 py-1 rounded-full z-20 pointer-events-none"
          style={{ background: 'var(--bg-panel)', color: 'var(--text-3)', border: '1px solid var(--border)' }}
        >
          {t('canvas.hint')} · {t('annotate.dblclickEdit')}
        </div>,
      )}
    </div>
  );
}
