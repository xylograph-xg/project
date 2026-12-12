"""Plot the measured and modelled window observables in the report."""
if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

import json
from pathlib import Path

import matplotlib
matplotlib.use('Agg')
from matplotlib import pyplot as plt
from matplotlib import font_manager
import numpy as np

from theory_lab.window_deletion.channel_audit import PREVIOUS, RUN


def main():
    fonts = [Path('/System/Library/Fonts/STHeiti Light.ttc')]
    for font in fonts:
        if font.exists():
            font_manager.fontManager.addfont(font)
            plt.rcParams['font.family'] = font_manager.FontProperties(fname=font).get_name()
            break
    plt.rcParams.update({'axes.spines.right':False, 'axes.spines.top':False,
                         'axes.unicode_minus':False,'font.size':10})
    q = json.loads((PREVIOUS/'oqao.json').read_text())[0]
    fig5 = json.loads((RUN/'oqao-figure5.json').read_text())['toluene']
    scores = json.loads((RUN/'score.json').read_text())['primary_rows']
    fig, (left,right) = plt.subplots(1,2,figsize=(10.7,4.4),layout='constrained')
    t = np.arange(12.5,100.,5.)
    for values,label,color,style,marker in [
        (q['measured_bins'],'补图 S2　59.61 μs','#16614c','-','o'),
        (fig5['mid_gates_in_pixel_height'],'正文 Fig.5　39.81 μs','#746196','-','s'),
        (q['optical']['core_full']['bin_flux_per_us'],'完整模型　32.46 μs','#26343f','--',None),
        (q['optical']['core_schur']['bin_flux_per_us'],'静态消元　141.10 μs','#bd541d','--',None)]:
        values = np.array(values)
        left.plot(t, values/values[0],label=label,color=color,linestyle=style,marker=marker,ms=3)
    left.set(title='OQAO / 甲苯的两个实绘入口',xlabel='发光箱中心（μs）',ylabel='光子箱强度 / 首箱强度',
             yscale='log',xlim=(9,101),ylim=(.05,1.28),yticks=[.05,.1,.2,.5,1.])
    left.set_yticklabels(['0.05','0.1','0.2','0.5','1'])
    left.legend(frameon=False,fontsize=9)
    right.axvspan(.9,1.1,color='#dcece5',label='预设 ±10%')
    right.axvline(1,color='#678375',lw=.8)
    y = np.arange(len(scores))[::-1]
    for tag,label,marker,color,offset in [
        ('static','静态消元','s','#bd541d',.11),('hard','直接硬删','x','#26343f',0.),
        ('hu_transfer','同材料实测转移','o','#16614c',-.12)]:
        vals=[row.get('hu_transfer') if tag=='hu_transfer' else row['predictions'][tag] for row in scores]
        select=np.array([v is not None for v in vals])
        ratio=[v/row['measured'] for v,row in zip(vals,scores) if v is not None]
        right.scatter(ratio,y[select]+offset,s=35,color=color,marker=marker,label=label)
    right.set(xscale='log',xlabel='预测窗寿命 / 实绘窗寿命',title='两份公开薄膜记录的冻结预测',
              yticks=y,yticklabels=[('Hu' if i<3 else 'Hua')+' · '+r['sample'] for i,r in enumerate(scores)],
              xlim=(.09,2500),ylim=(-1.65,4.55))
    right.set_xticks([.1,1,10,100,1000],labels=['0.1','1','10','100','1000'])
    right.legend(loc='lower left',ncol=2,fontsize=8,frameon=False)
    for ax in (left,right):
        ax.grid(axis='y',color='#dddddd',lw=.5)
        ax.set_axisbelow(True)
    fig.savefig(RUN/'window-evidence.png',dpi=180)
    plt.close(fig)


if __name__=='__main__':
    main()
