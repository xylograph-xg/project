"""Plot kinetic limits and morphology tests; all points come from archived calculations."""
import json
from research_paths import RESEARCH

import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt
from matplotlib.font_manager import FontProperties
from matplotlib.ticker import FuncFormatter
import numpy as np

OUT=RESEARCH / "exciton-loss-clock"


def load(name):
    return json.loads((OUT/name).read_text())


def draw():
    cn=FontProperties(fname='/System/Library/Fonts/Hiragino Sans GB.ttc')
    plt.rcParams.update({'font.family':cn.get_name(),'font.size':10,'axes.spines.right':False,
                         'axes.spines.top':False,'legend.frameon':False,'axes.unicode_minus':False})
    fig,axes=plt.subplots(2,2,figsize=(11.2,7.5),layout='constrained')
    blue='#19527a';teal='#14785e';orange='#ad4d22'
    ax=axes[0,0]
    x=np.geomspace(.02,1.3,180); upper=(np.sqrt(np.expm1(x*x))-x)/2
    ax.loglog(x,upper,color=blue,label='任意可逆网络的上界')
    examples=load('partition.json')['gaussian']['values']
    for key,mark,color,label in [('binary','o',orange,'两个能量子群'),('thirty_one_shells','s',teal,'31 个能量子群')]:
        ax.loglog([r['x'] for r in examples],[-r[key] for r in examples],linestyle='none',marker=mark,color=color,label=label)
    ax.set(xlabel='初始逆温差 × 平衡能量标准差',ylabel='低出热值的能量 / 标准差',title='单一高斯能谱也允许低于热值')
    ax.yaxis.set_major_formatter(FuncFormatter(lambda y,_: f'{y:.0e}'))
    ax.xaxis.set_major_formatter(FuncFormatter(lambda y,_: f'{y:g}'))
    ax.legend(fontsize=8)
    ax=axes[0,1]
    data=load('ensembles.json')['lattice']
    for name,label,color in [('2d-64-ma','二维，慢界面',blue),('3d-10-ma','三维，慢界面',teal),('3d-10-open','三维，开放界面',orange)]:
        row=next(r for r in data['results'] if r['name']==name)
        a=np.array(row['temperature_curve']);t=data['T']
        ax.plot(t,a[:,0],'.-',color=color,label=label);ax.fill_between(t,a[:,1],a[:,2],alpha=.12,color=color)
    ax.axhline(0,color='.4',lw=.8);ax.set(xlabel='浴温 (K)',ylabel='稳态能量减热值 (meV)',title='各网络固定损失率的变温曲线')
    ax.legend(fontsize=8)
    ax=axes[1,0];m=load('crosschecks.json')['morphology']
    for rad,label,color in [(1,'最近邻',blue),(3,'距离三格以内',orange)]:
        rows=[r for r in m if r['interface']==.0001 and r['radius']==rad]
        cell=[r['cell'] for r in rows];v=np.array([r['delta'][0] for r in rows])
        ax.errorbar(cell,v[:,0],yerr=[v[:,0]-v[:,1],v[:,2]-v[:,0]],fmt='o-',color=color,capsize=3,label=label)
    ax.axhline(0,color='.4',lw=.8);ax.set(xticks=[1,3,6,12],xlabel='棋盘形貌单个方域的边长（格）',ylabel='稳态能量减热值 (meV)',title='固定同一份 DOS，仅重排空间位置和跳距')
    ax.legend(fontsize=8)
    ax=axes[1,1];joint=load('crosschecks.json')['lifetime_yield'];v=np.array(joint['hull_tau_us_yield'])
    ax.fill(v[:,0],v[:,1],color=teal,alpha=.16);vv=np.vstack([v,v[0]])
    ax.plot(vv[:,0],vv[:,1],'-o',color=teal,ms=3)
    ax.plot([6,6],joint['yield_bounds'],lw=3,color=orange,label='寿命为 6 μs 的可达区间')
    ax.set(xlabel='每个新生激子的平均寿命 (μs)',ylabel='每激子发射光子数',title='四态例中寿命与发光产额的联合限制');ax.legend(fontsize=8)
    fig.savefig(OUT/'results.png',dpi=180)
    plt.close(fig)


if __name__=='__main__':
    draw()
