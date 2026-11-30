"""担当: kazuya. Visualize step9 summaries and original trajectory CSVs.
Only explicit result trials enter comparisons. Use --current-layout only for
logs collected with all 16 B / 10 C AOIs. Never mixes input directories.
"""
import argparse
import csv
import math
from pathlib import Path
from statistics import mean, median
from collections import defaultdict
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt


def read(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def num(row, field):
    try:
        v = float(row.get(field, ''))
        return v if math.isfinite(v) else None
    except (ValueError, TypeError):
        return None


def yes(row, field):
    return str(row.get(field, '')).lower() == 'true'


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument('--summary', required=True, type=Path, help='step9 output directory')
    p.add_argument('--input', required=True, type=Path, help='original files directory')
    p.add_argument('--output', required=True, type=Path, help='new figures directory')
    p.add_argument('--current-layout', action='store_true', help='enable AOI coverage and per-target plots only for current complete AOI layout')
    a = p.parse_args()
    root, summary, out = a.input.resolve(), a.summary.resolve(), a.output.resolve()
    if not root.is_dir(): p.error('Input directory not found')
    if out == root or root in out.parents or out == summary or summary in out.parents:
        p.error('Output must be outside input and summary directories')
    sessions = read(summary / 'integrated_session_summary.csv')
    looks = read(summary / 'gaze_looks.csv')
    keys = [s['session_key'] for s in sessions]
    if len(keys) != len(set(keys)): p.error('Duplicate session keys in step9 summary')
    out.mkdir(parents=True, exist_ok=False)
    messages = []
    colors = dict(A='#64748b', B='#2563eb', C='#15803d')
    recorded = [s for s in sessions if yes(s, 'include_in_result_analysis') and s['result_status']=='recorded']
    # Only recognized outcomes enter success rate, never missing or unknown outcomes.
    completed = [s for s in recorded if s['result'] in ('goal','timeout')]
    if len(completed)!=len(recorded): messages.append('Non-goal/timeout results excluded from comparisons; inspect result labels.')
    goals = [s for s in completed if s['result']=='goal' and num(s,'escape_time_sec') is not None]
    valid = [s for s in completed if yes(s,'include_in_gaze_analysis') and s['gaze_status'] in ('ok','zero_events')]
    by_key = defaultdict(list)
    for l in looks: by_key[l['session_key']].append(l)

    def save(fig, name):
        fig.tight_layout()
        fig.savefig(out / name, dpi=180, bbox_inches='tight')
        plt.close(fig)
        messages.append('Created: '+name)

    def compare(rows, field, ylabel, filename):
        groups = {c:[num(s,field) for s in rows if s['condition']==c and num(s,field) is not None] for c in 'ABC'}
        if not any(groups.values()):
            messages.append('Skipped (no eligible data): '+filename); return
        fig, ax = plt.subplots(figsize=(7,4.5))
        for i,c in enumerate('ABC'):
            vals=groups[c]
            if vals:
                ax.bar(i,mean(vals),color=colors[c],alpha=.35,width=.6)
                offsets=[0] if len(vals)==1 else [(.28*j/(len(vals)-1)-.14) for j in range(len(vals))]
                ax.scatter([i+x for x in offsets],vals,color=colors[c],s=25,alpha=.8,zorder=3)
                ax.plot([i-.24,i+.24],[median(vals)]*2,color='black',lw=1.5)
        ax.set_xticks(range(3),[f'{c} (n={len(groups[c])})' for c in 'ABC'])
        ax.set_ylabel(ylabel); ax.set_ylim(bottom=0); ax.grid(axis='y',alpha=.2)
        ax.set_title('Trial values, mean bars and median lines')
        save(fig,filename)

    compare(goals,'escape_time_sec','Escape time (s), goals only','escape_time_comparison.png')
    if completed:
        fig,ax=plt.subplots(figsize=(7,4.5))
        for i,c in enumerate('ABC'):
            rr=[s for s in completed if s['condition']==c]
            if rr:
                n=sum(s['result']=='goal' for s in rr)
                ax.bar(i,100*n/len(rr),color=colors[c]); ax.text(i,min(103,100*n/len(rr)+3),f'{n}/{len(rr)}',ha='center')
        ax.set_xticks(range(3),list('ABC')); ax.set_ylim(0,115); ax.set_ylabel('Goal rate (%)'); ax.set_title('Completed trials (goal or timeout)')
        save(fig,'goal_rate.png')
    else: messages.append('Skipped (no eligible results): goal_rate.png')
    compare(valid,'confirmed_count','Confirmed looks per trial','gaze_count_comparison.png')
    compare(valid,'total_gaze_sec','Total duration of confirmed looks (s)','gaze_duration_comparison.png')

    if a.current_layout:
        compare([s for s in valid if s['condition'] in 'BC'],'target_coverage','Fraction of configured AOIs with a confirmed look','gaze_coverage.png')
        targets=read(summary/'gaze_target_summary.csv')
        for c in 'BC':
            rr=[r for r in targets if r['condition']==c and (num(r,'valid_trials') or 0)>0]
            if not rr: continue
            fig,ax=plt.subplots(figsize=(8, max(4,len(rr)*.31)))
            ax.barh([r['target_id'] for r in rr],[num(r,'total_gaze_sec') or 0 for r in rr],color=colors[c]); ax.invert_yaxis(); ax.set_xlabel('Total duration (s), eligible trials'); ax.set_title(f'Condition {c}: target durations')
            save(fig,f'gaze_target_duration_{c}.png')
            trials=[s for s in valid if s['condition']==c]
            if trials:
                ids=[r['target_id'] for r in rr]
                counts=[[sum(l['target_id']==target and l['look_status']=='complete' for l in by_key[s['session_key']]) for target in ids] for s in trials]
                fig,ax=plt.subplots(figsize=(max(8,len(ids)*.5),max(3,len(trials)*.36+2)))
                im=ax.imshow(counts,aspect='auto',cmap='Blues',vmin=0,vmax=max(1,max(map(max,counts))))
                ax.set_xticks(range(len(ids)),ids,rotation=70,ha='right'); ax.set_yticks(range(len(trials)),[s['session_key'] for s in trials],fontsize=7); fig.colorbar(im,ax=ax,label='Confirmed looks'); ax.set_title(f'Condition {c}: trial x target')
                save(fig,f'gaze_target_heatmap_{c}.png')
    else: messages.append('Coverage and per-target plots skipped: use --current-layout only for full AOI layout data.')

    scatter=[s for s in valid if s['condition'] in 'BC' and s['result']=='goal' and num(s,'confirmed_count') is not None and num(s,'escape_time_sec') is not None]
    if scatter:
        fig,ax=plt.subplots(figsize=(7,4.5))
        for c in 'BC':
            rr=[s for s in scatter if s['condition']==c]
            if rr: ax.scatter([num(s,'confirmed_count') for s in rr],[num(s,'escape_time_sec') for s in rr],label=f'{c} (n={len(rr)})',color=colors[c])
        ax.set_xlabel('Confirmed looks'); ax.set_ylabel('Escape time (s)'); ax.set_title('Descriptive only: no causal inference'); ax.legend(); ax.grid(alpha=.2)
        save(fig,'gaze_vs_escape_time.png')
    else: messages.append('Skipped (no eligible B/C goals): gaze_vs_escape_time.png')

    # Per-trial XZ projection, not a floor plan; distinguish height in a separate panel.
    for s in valid:
        key=s['session_key']; name=s.get('track_file','')
        if not name: messages.append(f'Skipped trajectory {key}: missing track path'); continue
        path=(root / name.replace('\\','/')).resolve()
        if root not in path.parents or path.name != key+'_track.csv' or not path.is_file():
            messages.append(f'Skipped trajectory {key}: invalid or missing path'); continue
        try:
            track=read(path)
            points=[tuple(num(r,f) for f in ('t','pos_x','pos_y','pos_z')) for r in track]
            if not points or any(None in pt for pt in points): raise ValueError('missing or invalid track values')
            if any(b[0]<a[0] for a,b in zip(points,points[1:])): raise ValueError('non-monotonic track time')
            t,x,y,z=zip(*points)
            fig,ax=plt.subplots(figsize=(8,6))
            ax.plot(x,z,color='#2563eb',lw=1.4,label='Trajectory (XZ)')
            ax.scatter([x[0],x[-1]],[z[0],z[-1]],c=['#15803d','#64748b'],s=55,label='Start / end')
            ll=[l for l in by_key[key] if l['look_status']=='complete' and num(l,'head_x') is not None and num(l,'head_z') is not None]
            if ll:
                ax.scatter([num(l,'head_x') for l in ll],[num(l,'head_z') for l in ll],color='#dc2626',marker='x',s=65,label='Head position at confirmation',zorder=5)
                for l in ll: ax.annotate(l['target_id'],(num(l,'head_x'),num(l,'head_z')),xytext=(4,5),textcoords='offset points',fontsize=7)
            ax.set_aspect('equal',adjustable='datalim'); ax.set_xlabel('World X'); ax.set_ylabel('World Z'); ax.set_title(key+'\nXZ projection: floors may overlap'); ax.legend(fontsize=8); ax.grid(alpha=.2)
            save(fig,'trajectory_'+key+'.png')
            fig,ax=plt.subplots(figsize=(8,3.5)); ax.plot(t,y,color='#2563eb'); ax.set_xlabel('Elapsed time (s)'); ax.set_ylabel('World Y'); ax.set_title(key+' | Height profile'); ax.grid(alpha=.2); save(fig,'height_'+key+'.png')
        except (ValueError,OSError,csv.Error) as e: messages.append(f'Skipped trajectory {key}: {e}')
    report=[f'Detected trials: {len(sessions)}',f'Completed trials (goal/timeout): {len(completed)}',f'Eligible gaze trials: {len(valid)}','Plots are trial-level descriptive statistics, not independent participant estimates.','Gaze means head-direction estimate, not eye tracking.']+messages
    (out/'visualization_report.txt').write_text('\n'.join(report)+'\n',encoding='utf-8')
    print('\n'.join(report)); print('Output:',out)

if __name__=='__main__': main()
