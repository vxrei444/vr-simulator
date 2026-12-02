"""Minimum evacuation analysis, one immutable Quest CSV snapshot. No NavMesh metrics."""
import argparse, csv, math, statistics, subprocess, sys, re, json
from collections import defaultdict, Counter
from pathlib import Path
import matplotlib
matplotlib.use('Agg')
import matplotlib.pyplot as plt

MOCK = '20261202_155740_P01_B'
OUTCOMES = ('goal','timeout','aborted')
STOP_SPEED = 0.36  # Unity units/s, provisional head-XZ speed threshold
STOP_MIN = 1.0
MAX_GAP = 0.5

def read(p):
    with p.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))

def write(p, rows, fields):
    with p.open('x', encoding='utf-8-sig', newline='') as f:
        w=csv.DictWriter(f,fieldnames=fields); w.writeheader(); w.writerows(rows)

def num(s):
    v=float(s)
    if not math.isfinite(v): raise ValueError('nonfinite number')
    return v

def mean(v):
    v=[x for x in v if x is not None]
    return statistics.mean(v) if v else None

def motion(p, end):
    points=[]
    for r in read(p):
        pt=tuple(num(r[k]) for k in ('t','pos_x','pos_y','pos_z'))
        if pt[0]<0 or any(abs(x)>1000 for x in pt[1:]): raise ValueError('invalid track coordinates/time')
        if points and pt[0]==points[-1][0]:
            if pt!=points[-1]: raise ValueError('conflicting same-time coordinates')
            continue
        points.append(pt)
    if len(points)<2 or abs(points[-1][0]-end)>.002: raise ValueError('insufficient track or end mismatch')
    distance=distance3=run=stop=0.; nstop=0
    for a,b in zip(points,points[1:]):
        dt=b[0]-a[0]; d=math.hypot(b[1]-a[1],b[3]-a[3]); d3=math.dist(a[1:],b[1:])
        if not 0<dt<=MAX_GAP or d3>20: raise ValueError('track gap/order/jump requires review')
        distance+=d; distance3+=d3
        if d/dt<=STOP_SPEED: run+=dt
        else:
            if run>=STOP_MIN: stop+=run; nstop+=1
            run=0.
    if run>=STOP_MIN: stop+=run; nstop+=1
    observed=points[-1][0]-points[0][0]
    return dict(track_samples=len(points),observed_track_sec=observed,distance_xz_units=distance,
                distance_3d_head_units=distance3,mean_xz_speed_units_sec=distance/observed,
                low_motion_xz_sec=stop,low_motion_xz_count=nstop,low_motion_xz_fraction=stop/observed),points

def gaze(p,r):
    rows=read(p); end=num(r['escape_time_sec']); seen=set(); intervals=[]; settings=set()
    for x in rows:
        if any(x[k]!=r[k] for k in ('session_key','participant_id','condition')): raise ValueError('gaze identity mismatch')
        ident=(x['session_id'],x['look_id'])
        if ident in seen: raise ValueError('duplicate raw interval')
        seen.add(ident)
        a,b,d=(num(x[k]) for k in ('look_start_elapsed_sec','last_visible_elapsed_sec','look_duration_sec'))
        flag=x['threshold_confirmed']; threshold=num(x['threshold_sec'])
        settings.add((num(x['centre_angle_deg']),num(x['max_distance_units']),threshold))
        if a<0 or b<a or b>end+.003 or d<0 or abs(b-a-d)>.003 or flag not in ('0','1') or threshold<=0: raise ValueError('invalid gaze duration/time/flag')
        if flag=='1' and d<threshold-.003 or flag=='0' and d>threshold+.003: raise ValueError('gaze threshold mismatch')
        intervals.append((a,b,d,flag,x['target_id']))
    if len(settings)>1: raise ValueError('mixed gaze settings within trial')
    intervals.sort()
    if any(b>c+.002 for (_,b,*_), (c,*rest) in zip(intervals,intervals[1:])): raise ValueError('overlapping gaze intervals')
    if r['condition']=='A':
        if rows: raise ValueError('unexpected gaze target in A')
        return dict(gaze_status='not_applicable'),[]
    if any(not x[4].startswith(r['condition']+'_Arrow_') for x in intervals): raise ValueError('unexpected gaze target ID')
    conf=[x for x in intervals if x[3]=='1']; total=sum(x[2] for x in intervals)
    return dict(gaze_status='ok',gaze_intervals=len(intervals),gaze_confirmed=len(conf),
                gaze_total_sec=total,gaze_confirmed_sec=sum(x[2] for x in conf),
                gaze_unique_targets=len({x[4] for x in intervals}),gaze_sec_per_min=total/end*60 if end>0 else None),intervals

def plot_trial(path,r,pts,looks):
    t,x,y,z=zip(*pts); fig, ax=plt.subplots(1,2,figsize=(10,4))
    ax[0].plot(x,z,lw=.9); ax[0].scatter([x[0],x[-1]],[z[0],z[-1]],marker='o'); ax[0].set(xlabel='X [Unity units]',ylabel='Z [Unity units]',title='XZ trajectory (floors overlap)'); ax[0].set_aspect('equal',adjustable='datalim')
    ax[1].plot(t,y,lw=.9)
    for a,b,d,flag,target in looks: ax[1].axvspan(a,b,alpha=.12)
    ax[1].set(xlabel='Elapsed [s]',ylabel='Head Y [Unity units]',title='Height; shaded: raw gaze')
    fig.suptitle(f"{r['session_key']} | {r['result']} | {r['analysis_scope']}"); fig.tight_layout(); fig.savefig(path,dpi=130); plt.close(fig)

def main():
    ap=argparse.ArgumentParser(description=__doc__); ap.add_argument('--input',type=Path,required=True); ap.add_argument('--output',type=Path,required=True); ap.add_argument('--research-allowlist',type=Path,help='Explicitly approved CSV with build_id,session_key; otherwise QA only')
    a=ap.parse_args(); root=a.input.resolve(); out=a.output.resolve()
    if out.exists() or out==root or root in out.parents or not (root/'evacuation_results_v2.csv').is_file(): ap.error('Use one files snapshot and a NEW output outside input')
    scope='research_reviewed' if a.research_allowlist else 'qa_only'
    allowed=set()
    if a.research_allowlist:
        rr=read(a.research_allowlist); allowed={(x['build_id'],x['session_key']) for x in rr}
        if not allowed or len(allowed)!=len(rr) or any(not b or k==MOCK or not re.fullmatch(r'\d{8}_\d{6}_P\d+_[ABC]',k) for b,k in allowed): ap.error('Invalid/duplicate/known mock allowlist entry')
    inv=Path(__file__).with_name('kazuya_step24_session_inventory_v2.py'); subprocess.run([sys.executable,str(inv),'--input',str(root),'--output',str(out/'Inventory')],check=True)
    catalog=read(out/'Inventory/session_catalog.csv'); issues=read(out/'Inventory/inventory_issues.csv')
    errors={r['session_key'] for r in issues if r['level']=='error'}
    if '' in errors: raise SystemExit('Unassigned error: inspect Inventory before analysis')
    if len({r['session_key'] for r in catalog})!=len(catalog): raise SystemExit('Duplicate catalog keys')
    known={(r['build_id'],r['session_key']) for r in catalog if r['result_source']=='v2'}
    if allowed-known: raise SystemExit('Allowlist contains sessions not found in this snapshot')
    rows=[]; excludes=[]; metric_issues=[]; groups=defaultdict(list); (out/'Trajectories').mkdir()
    basefields=['session_key','participant_id','condition','build_id','session_type','result','escape_time_sec','analysis_scope']
    mfields=['track_samples','observed_track_sec','distance_xz_units','distance_3d_head_units','mean_xz_speed_units_sec','low_motion_xz_sec','low_motion_xz_count','low_motion_xz_fraction']
    gfields=['gaze_status','gaze_intervals','gaze_confirmed','gaze_total_sec','gaze_confirmed_sec','gaze_unique_targets','gaze_sec_per_min']
    for c in catalog:
        key=c['session_key']; reason=''
        if c['result_source']!='v2': reason='legacy_or_missing_result'
        elif key in errors or c['status']!='basic_checks_ok': reason='inventory_review_required'
        elif c['condition'] not in ('A','B','C') or c['result'] not in OUTCOMES or not c['build_id'] or c['session_type'] not in ('development','production'): reason='invalid_fields'
        elif a.research_allowlist and ((c['build_id'],key) not in allowed or c['session_type']!='production' or c['participant_id']=='P00' or key==MOCK): reason='not_approved_production'
        r={k:c.get(k,'') for k in basefields}; r['analysis_scope']=scope
        if reason: excludes.append(dict(r,reason=reason)); continue
        r['escape_time_sec']=num(c['escape_time_sec']); pts=[]; looks=[]; r['motion_status']='ok'
        try: m,pts=motion(root/c['track_file'],r['escape_time_sec']); r.update(m)
        except (ValueError,KeyError,OSError) as e: r['motion_status']='review_required'; metric_issues.append(dict(session_key=key,metric='motion',message=str(e)))
        try: g,looks=gaze(root/c['raw_file'],r); r.update(g)
        except (ValueError,KeyError,OSError) as e: r['gaze_status']='review_required'; metric_issues.append(dict(session_key=key,metric='gaze',message=str(e)))
        rows.append(r); groups[(r['build_id'],r['condition'])].append(r)
        if pts: plot_trial(out/'Trajectories'/f'{key}.png',r,pts,looks)
    write(out/'session_metrics.csv',rows,basefields+['motion_status']+mfields+gfields)
    write(out/'excluded_sessions.csv',excludes,basefields+['reason']); write(out/'metric_issues.csv',metric_issues,['session_key','metric','message'])
    summary=[]; behavior=[]
    for (build,cond),rs in sorted(groups.items()):
        counts=Counter(r['result'] for r in rs); g,to,ab=(counts[k] for k in OUTCOMES); n=len(rs)
        summary.append(dict(build_id=build,condition=cond,analysis_scope=scope,n_trials=n,n_distinct_ids=len({r['participant_id'] for r in rs}),n_goal=g,n_timeout=to,n_aborted=ab,mean_goal_time_sec=mean([r['escape_time_sec'] for r in rs if r['result']=='goal']),mean_goal_timeout_end_sec=mean([r['escape_time_sec'] for r in rs if r['result']!='aborted']),goal_rate_non_aborted=g/(g+to) if g+to else None,goal_fraction_all=g/n,aborted_fraction_all=ab/n))
        for outcome in OUTCOMES:
            subset=[r for r in rs if r['result']==outcome]
            if not subset: continue
            behavior.append(dict(build_id=build,condition=cond,result=outcome,analysis_scope=scope,n_trials=len(subset),n_motion=sum(r['motion_status']=='ok' for r in subset),n_gaze=sum(r['gaze_status']=='ok' for r in subset),mean_distance_xz_units=mean([r.get('distance_xz_units') for r in subset]),mean_low_motion_xz_sec=mean([r.get('low_motion_xz_sec') for r in subset]),mean_gaze_confirmed=mean([r.get('gaze_confirmed') for r in subset]),mean_gaze_total_sec=mean([r.get('gaze_total_sec') for r in subset]),mean_gaze_sec_per_min=mean([r.get('gaze_sec_per_min') for r in subset])))
    sf=['build_id','condition','analysis_scope','n_trials','n_distinct_ids','n_goal','n_timeout','n_aborted','mean_goal_time_sec','mean_goal_timeout_end_sec','goal_rate_non_aborted','goal_fraction_all','aborted_fraction_all']; bf=['build_id','condition','result','analysis_scope','n_trials','n_motion','n_gaze','mean_distance_xz_units','mean_low_motion_xz_sec','mean_gaze_confirmed','mean_gaze_total_sec','mean_gaze_sec_per_min']
    write(out/'condition_outcomes.csv',summary,sf); write(out/'condition_behavior_by_outcome.csv',behavior,bf)
    for build in sorted({r['build_id'] for r in rows}):
        safe=re.sub('[^A-Za-z0-9_-]','_',build); sub=[r for r in rows if r['build_id']==build]; fig,axs=plt.subplots(2,2,figsize=(10,8))
        for ax,(field,title) in zip(axs.flat,[('escape_time_sec','Elapsed [s] (all outcomes)'),('distance_xz_units','Horizontal distance [Unity units]'),('low_motion_xz_sec','Low horizontal motion [s]'),('gaze_total_sec','Raw gaze duration [s]; A not applicable')]):
            for j,outcome in enumerate(OUTCOMES):
                for i,cond in enumerate('ABC'):
                    vals=[r[field] for r in sub if r['result']==outcome and r['condition']==cond and r.get(field) is not None]
                    if vals: ax.scatter([i+(j-1)*.19]*len(vals),vals,label=outcome if i==next(k for k,c in enumerate('ABC') if any(r['result']==outcome and r['condition']==c and r.get(field) is not None for r in sub)) else None,marker=('o','s','x')[j])
            ax.set_xticks(range(3),list('ABC')); ax.set_title(title); ax.grid(alpha=.2)
            if ax.get_legend_handles_labels()[0]: ax.legend()
        fig.suptitle(f'{scope} | build {build}'); fig.tight_layout(); fig.savefig(out/f'comparison_{safe}.png',dpi=150); plt.close(fig)
    (out/'analysis_settings.json').write_text(json.dumps(dict(scope=scope,stop_speed_xz_units_sec=STOP_SPEED,minimum_low_motion_sec=STOP_MIN,max_sample_gap_sec=MAX_GAP,distance_unit='Unity world units',detour_ratio='not computed',known_mock_excluded_from_research=MOCK),indent=2),encoding='utf-8')
    print(f'Included: {len(rows)}; excluded: {len(excludes)}; metric issues: {len(metric_issues)}; scope: {scope}')
    for r in summary: print(r['condition'],r['n_trials'],r['n_goal'],r['n_timeout'],r['n_aborted'],r['mean_goal_time_sec'])
    print('Output:',out)
    if a.research_allowlist and (metric_issues or allowed-{(r['build_id'],r['session_key']) for r in rows}): raise SystemExit('Approved sessions excluded or metrics require review; do not finalize research results')

if __name__=='__main__': main()
