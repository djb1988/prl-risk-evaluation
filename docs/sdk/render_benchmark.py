"""Render retained measurements with matplotlib; never invent missing timings."""
import argparse
import json
from pathlib import Path


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('measurement',type=Path)
    parser.add_argument('output_svg',type=Path)
    parser.add_argument('--preview-png',type=Path)
    args=parser.parse_args()
    import matplotlib
    matplotlib.use('Agg')
    import matplotlib.pyplot as plt
    from matplotlib.lines import Line2D
    data=json.loads(args.measurement.read_text())
    plt.rcParams.update({'font.family':'DejaVu Sans','svg.fonttype':'none','svg.hashsalt':'prl-v15-synthetic-latency'})
    fig,ax=plt.subplots(figsize=(11.5,6.6))
    medians=[]; p95s=[]; labels=[]
    for index,row in enumerate(data['series']):
        median=row['summary']['median_ns']/1e6
        p95=row['summary']['p95_nearest_rank_ns']/1e6
        color='#2457a7' if row['interface']=='python_api' else '#b45417'
        ax.plot([median,p95],[index,index],color=color,linewidth=2)
        ax.scatter([median],[index],color=color,s=65,zorder=3)
        ax.scatter([p95],[index],color=color,s=70,marker='>',zorder=3)
        ax.annotate(f'{median:.3f} / {p95:.3f} ms',(p95,index),xytext=(10,0),textcoords='offset points',va='center',fontsize=9)
        medians.append(median);p95s.append(p95)
        labels.append(row['workload']+'  |  '+('API' if row['interface']=='python_api' else 'CLI incl. startup'))
    ax.set_xscale('log')
    ax.set_xlim(min(medians)*0.65,max(p95s)*12)
    ax.set_yticks(range(len(labels)),labels)
    ax.invert_yaxis()
    ax.grid(True,axis='x',which='both',alpha=.2)
    ax.set_xlabel('Elapsed milliseconds, logarithmic scale; annotations: median / p95')
    ax.set_title('Fixed synthetic fixtures: installed Python API and CLI latency',loc='left',weight='bold',pad=22)
    ax.spines[['top','right']].set_visible(False)
    ax.legend(handles=[Line2D([0],[0],color='#2457a7',marker='o',label='API: loaded request to returned object'),
                       Line2D([0],[0],color='#b45417',marker='>',label='CLI: full local process and pipes')],
              loc='upper center',bbox_to_anchor=(.5,-.16),frameon=False)
    samples={row['interface']:row['summary']['samples'] for row in data['series']}
    fig.text(.02,.025,f"{samples['python_api']} measured API calls and {samples['python_cli']} CLI processes per fixture; warmups excluded.\n"
             'One shared local environment, small workloads, no network. Raw samples and exact timing boundaries accompany this chart.\n'
             'This run does not establish a service SLA, scaling behavior or comparative vendor performance.',fontsize=9,color='#444444')
    fig.tight_layout(rect=(.01,.17,.99,.98))
    args.output_svg.parent.mkdir(parents=True,exist_ok=True)
    fig.savefig(args.output_svg,format='svg',metadata={'Date':None,'Description':data['scope']})
    if args.preview_png:
        fig.savefig(args.preview_png,format='png',dpi=140,metadata={'Description':data['scope']})
    plt.close(fig)
    print(json.dumps({'status':'PASS','chart':args.output_svg.name,'series':len(data['series'])},sort_keys=True))


if __name__ == '__main__': main()
