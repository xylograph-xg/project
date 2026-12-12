if __name__ == "__main__" and not __package__:
    from research_paths import script_package
    __package__ = script_package(__file__)

from . import RUN
import json
import matplotlib


def main():
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.ticker import PercentFormatter

    root=RUN
    data=json.loads((root/'charge_sensitivity.json').read_text())
    fig,(ax,bx)=plt.subplots(1,2,figsize=(9.2,3.6),layout='constrained')
    colors=['#146a7a','#c25a22']
    selected=[r for r in data['boxes'] if r['temp']==25]
    ax.axvspan(*selected[0]['obs'],color='#dce7eb',label='Published PL error bar')
    for j,label in enumerate(['near','far','any']):
        for i,k in enumerate([2.5,3.]):
            row=next(r for r in selected if r['site']==label and r['k']==k)
            y=2-j+(.13 if i==0 else -.13)
            ax.plot(row['loss'],[y,y],color=colors[i],lw=3,marker='|',ms=9)
    ax.set(yticks=[2,1,0],yticklabels=['0–2 nm','8–10 nm','0–10 nm'],
           xlabel='Detected photon loss',title='A   Allowed loss at fixed spatial support', ylim=(-.5,2.6))
    ax.legend(frameon=False,fontsize=8,loc='lower left')
    for j,label in enumerate(['centers','box']):
        for i,k in enumerate([2.5,3.]):
            row=next(r for r in data['spill'] if r['n']==101 and r['D']==20 and r['k']==k and r['inputs']==label)
            val=sum(row['spill'])/2
            y=1-j+(.12 if i==0 else -.12)
            bx.plot([0,val],[y,y],color=colors[i],lw=3)
            bx.plot(val,y,'o',color=colors[i],label=f'$k_{{TP}}$ = {k:.1f}' if j==0 else None)
            bx.annotate(f'{100*val:.1f}%',(val,y),xytext=(5,0),textcoords='offset points',va='center',fontsize=9)
    bx.set(yticks=[1,0],yticklabels=['Centers','Error bars'],xlim=(-.02,.65),ylim=(-.55,1.6),
           xlabel='Minimum fraction of holes at x > 2 nm',title='B   Spatial bound within the local model')
    bx.legend(frameon=False,fontsize=8,ncol=2,loc='lower right')
    for a in [ax,bx]:
        a.xaxis.set_major_formatter(PercentFormatter(xmax=1,decimals=0))
        a.spines[['right','top']].set_visible(False)
    fig.suptitle('25 °C deposition   ·   D = 20 nm²/µs   ·   rate constants in 10⁻¹³ cm³/s',fontsize=12)
    fig.savefig(root/'charge-bounds.png',dpi=180)


if __name__ == "__main__":
    main()
