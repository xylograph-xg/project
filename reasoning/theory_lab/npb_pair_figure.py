"""Plot the observed early NPB gates and the extra spectral measurement for the explicit pair."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
import numpy as np
from matplotlib.font_manager import FontProperties
from scipy.stats import binom

from theory_lab.npb_photon_balance import OUT


def main():
    font = FontProperties(family=['Hiragino Sans GB', 'Noto Sans CJK SC', 'DejaVu Sans'])
    plt.rcParams.update({'font.family': font.get_family(), 'axes.spines.top': False,
                         'axes.spines.right': False, 'axes.unicode_minus': False})
    data = json.loads((OUT / 'early-pair-subband.json').read_text())
    fig, axes = plt.subplots(1, 3, figsize=(12.3, 3.7), layout='constrained')
    for ax, channel, title in zip(axes[:2], ['PH', 'DF'], ['磷光通道', '延迟荧光通道']):
        rows = [r for r in data['all_early_rows'] if r['channel'] == channel]
        for label, color, style, name in [('opening', '#13796d', '-', '以标签为门起点'),
                                          ('centered', '#9c5124', '--', '以标签为门中心')]:
            items = [r for r in rows if r['label'] == label]
            for j, item in enumerate(items):
                ax.plot(item['edges_ms'], [item['shared']] * 2, color=color, ls=style,
                        lw=2, label=name if j == 0 else None)
        early = [r for r in rows if r['label'] == 'opening']
        ax.scatter([r['nominal_ms'] for r in early], [r['observed'] for r in early],
                   c='#262626', s=20, label='原图图符', zorder=3)
        ax.set(title=title, xlabel='泵浦后时间 (ms)', ylabel='强度（原图单位）', xlim=(0.94, 2.1))
        if channel == 'PH':
            ax.legend(fontsize=8, frameon=False)
    ax = axes[-1]
    plan = data['count_design']
    n, cutoff = plan['parent_signal_photons'], plan['cutoff']
    p1, p2 = data['leak_model_p_upper'], data['pure_model_p_lower']
    x = np.arange(int(n*p1-3.6*np.sqrt(n/4)), int(n*p2+3.6*np.sqrt(n/4))+1)
    for prob, color, label in [(p1, '#13796d', '串入模型上界'), (p2, '#93444b', '零串入模型下界')]:
        ax.plot(x, binom.pmf(x, n, prob), color=color, label=label)
        peak = int(n*prob)
        ax.text(peak, binom.pmf(peak, n, prob)+.0006, label, ha='center', color=color, fontsize=8)
    ax.axvline(cutoff+.5, color='#555555', lw=1, ls='--', label=f'计数分界 {cutoff}/{cutoff+1}')
    ax.set(title=f'首门新增读数 · 共 {n:,} 个光子', xlabel='其中红侧光子数', ylabel='概率')
    ax.set_ylim(0, .0224)
    ax.text(cutoff+.5, .0009, f'{cutoff}/{cutoff+1}', ha='center',
            bbox={'facecolor': 'white', 'edgecolor': 'none', 'pad': 1}, fontsize=8)
    for ax in axes:
        ax.grid(axis='y', color='#eeeeee', lw=.75)
        ax.set_axisbelow(True)
    fig.savefig(OUT / 'early-pair-gates.png', dpi=160)
    plt.close(fig)


if __name__ == '__main__':
    main()
