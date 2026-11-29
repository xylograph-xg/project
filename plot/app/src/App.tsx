import '../../../tools/visual_panel/src/panel.js';
import { createElement, useEffect } from 'react';
import { useStore } from './store/useStore';
import { TopBar } from './components/layout/TopBar';
import { RightPanel } from './components/layout/RightPanel';
import { DataPanel } from './components/data/DataPanel';
import { ChartCanvas } from './components/chart/ChartCanvas';
import { FreeCanvas } from './components/freecanvas/FreeCanvas';
import { startFitWindowSync } from './lib/fitWindows';

export default function App() {
  const mode = useStore((s) => s.mode);
  useEffect(startFitWindowSync, []);

  return createElement('visual-workspace', null,
    <div slot="toolbar"><TopBar /></div>,
    mode === 'chart' && <div slot="navigation" className="flex flex-col h-full min-h-0"><DataPanel /></div>,
    mode === 'chart' ? <ChartCanvas /> : <FreeCanvas />,
    <div slot="inspector" className="h-full min-h-0"><RightPanel /></div>,
  );
}
