"""担当: kazuya. Read one VRsimulator/files directory, never modify source CSVs.
Usage: py kazuya_step9_gaze_analysis.py --input <files> --output <new directory>
P00 excluded unless --include-p00. Editor/test logs should be kept separate.
"""
import argparse
import csv
import math
import re
from collections import defaultdict
from datetime import datetime
from pathlib import Path
from statistics import mean, median

TR = re.compile(r'^(\d{8}_\d{6})_(P\d+)_(A|B|C)_(track|events)\.csv$')
GZ = re.compile(r'^gaze_(P\d+)_(A|B|C)_(\d{8}_\d{6})_\d{3}_[0-9a-fA-F]+\.csv$')
G_FIELDS = {'session_id','participant_id','condition','target_id','look_id','event_type',
            'event_elapsed_sec','look_start_elapsed_sec','look_duration_sec','head_x','head_y','head_z'}
R_FIELDS = {'start_datetime','participant_id','condition','result','escape_time_sec','goal_name'}


def read_csv(path, required=()):
    with path.open(encoding='utf-8-sig', newline='') as f:
        reader = csv.DictReader(f)
        if not reader.fieldnames or not set(required).issubset(reader.fieldnames):
            raise ValueError('missing CSV columns')
        rows = list(reader)
        if any(None in row or None in row.values() for row in rows):
            raise ValueError('CSV row length differs from header')
        return rows


def number(v):
    n = float(v)
    if not math.isfinite(n):
        raise ValueError('non-finite value')
    return n


def write_csv(path, fields, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        writer = csv.DictWriter(f, fieldnames=fields, extrasaction='ignore')
        writer.writeheader()
        writer.writerows(rows)


def make_key(stamp, participant, condition):
    return f'{stamp}_{participant}_{condition}'


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--input', required=True, type=Path)
    ap.add_argument('--output', required=True, type=Path)
    ap.add_argument('--include-p00', action='store_true')
    args = ap.parse_args()
    root, out = args.input.resolve(), args.output.resolve()
    if not root.is_dir() or not any((root / x).exists() for x in ('Logs','EvacLogs','evacuation_results.csv')):
        ap.error('Input must be the files directory containing Logs, EvacLogs or evacuation_results.csv')
    if out == root or root in out.parents:
        ap.error('Use an output directory outside the input directory')
    out.mkdir(parents=True, exist_ok=False)
    sessions = defaultdict(lambda: defaultdict(list))
    issues, looks = [], []

    def warn(key, file, message):
        issues.append(dict(session_key=key, file=str(file), issue=message))

    def add(key, kind, value):
        if args.include_p00 or key.split('_')[2] != 'P00':
            sessions[key][kind].append(value)

    for p in sorted((root / 'EvacLogs').glob('*.csv')):
        m = TR.fullmatch(p.name)
        if m:
            stamp, pid, cond, kind = m.groups()
            add(make_key(stamp,pid,cond),kind,p)
        elif p.name.endswith(('_track.csv','_events.csv')):
            warn('',p,'unrecognized trajectory filename')
    for p in sorted((root / 'Logs').glob('gaze_*.csv')):
        m = GZ.fullmatch(p.name)
        if m:
            pid, cond, stamp = m.groups()
            add(make_key(stamp,pid,cond),'gaze',p)
        else:
            warn('',p,'unrecognized gaze filename')
    result_file = root / 'evacuation_results.csv'
    if result_file.exists():
        try:
            for r in read_csv(result_file,R_FIELDS):
                try:
                    pid, cond = r['participant_id'],r['condition']
                    if not re.fullmatch(r'P\d+',pid) or cond not in ('A','B','C'):
                        raise ValueError('unexpected participant or condition')
                    stamp = datetime.strptime(r['start_datetime'],'%Y-%m-%d %H:%M:%S').strftime('%Y%m%d_%H%M%S')
                    add(make_key(stamp,pid,cond),'result',r)
                except ValueError as e:
                    warn('',result_file,str(e))
        except (ValueError,OSError,csv.Error) as e:
            warn('',result_file,str(e))

    summary = []
    for key, files in sorted(sessions.items()):
        _,_,pid,cond = key.split('_')
        row = dict(session_key=key, participant_id=pid, condition=cond,
                   track_file='', events_file='', gaze_file='', result_status='missing',
                   result='', escape_time_sec=None, gaze_status='missing',
                   confirmed_count=None, complete_look_count=None, total_gaze_sec=None,
                   unique_targets=None, target_coverage=None, first_confirmed_sec=None)
        for kind in ('track','events','gaze'):
            paths = files[kind]
            if len(paths)==1:
                row[kind+'_file'] = str(paths[0].relative_to(root))
            elif len(paths)>1:
                warn(key,'; '.join(map(str,paths)),f'ambiguous {kind} files')
        if len(files['result'])==1:
            r=files['result'][0]
            try:
                sec=number(r['escape_time_sec'])
                if sec<0 or not r['result'].strip():
                    raise ValueError('invalid result')
                row.update(result_status='recorded', result=r['result'].strip().lower(),escape_time_sec=sec)
            except ValueError as e:
                row['result_status']='invalid'
                warn(key,result_file,str(e))
        elif len(files['result'])>1:
            row['result_status']='ambiguous'
            warn(key,result_file,'multiple result rows for the same key')
        if len(files['gaze'])>1:
            row['gaze_status']='ambiguous'
        elif len(files['gaze'])==1:
            p=files['gaze'][0]
            try:
                data=read_csv(p,G_FIELDS)
                # session_key is optional in older files. For header-only files use filename.
                groups=defaultdict(list)
                ids=set()
                for r in data:
                    if r['participant_id']!=pid or r['condition']!=cond or (r.get('session_key') and r['session_key']!=key):
                        raise ValueError('filename and CSV identity mismatch')
                    if not all(r[x] for x in ('session_id','look_id','target_id')):
                        raise ValueError('missing look identity')
                    ids.add(r['session_id'])
                    groups[(r['session_id'],r['look_id'])].append(r)
                if len(ids)>1:
                    raise ValueError('multiple gaze session IDs in one file')
                local=[]
                for (sid,lid), events in groups.items():
                    cs=[e for e in events if e['event_type']=='confirmed']
                    es=[e for e in events if e['event_type']=='ended']
                    if len(cs)!=1 or len(es)>1 or len(cs)+len(es)!=len(events):
                        raise ValueError(f'invalid event pair: look {lid}')
                    c=cs[0]; e=es[0] if es else None
                    confirmed=number(c['event_elapsed_sec']); start=number(c['look_start_elapsed_sec'])
                    c_duration=number(c['look_duration_sec'])
                    if start<0 or confirmed<start or c_duration<2.999:
                        raise ValueError(f'invalid confirmed time: look {lid}')
                    duration=None
                    if e is not None:
                        duration=number(e['look_duration_sec'])
                        if e['target_id']!=c['target_id'] or abs(number(e['look_start_elapsed_sec'])-start)>0.002 or duration+0.002<c_duration or number(e['event_elapsed_sec'])<confirmed:
                            raise ValueError(f'inconsistent ended event: look {lid}')
                    local.append(dict(session_key=key,session_id=sid,participant_id=pid,condition=cond,
                                      look_id=lid,target_id=c['target_id'],confirmed_elapsed_sec=confirmed,
                                      look_start_elapsed_sec=start,duration_sec=duration,
                                      head_x=number(c['head_x']),head_y=number(c['head_y']),head_z=number(c['head_z']),
                                      look_status='complete' if e is not None else 'unclosed'))
                complete=[l for l in local if l['look_status']=='complete']
                targets={l['target_id'] for l in local}
                allowed={f'{cond}_Arrow_{i:02d}' for i in range({'A':0,'B':16,'C':10}[cond])}
                if not targets.issubset(allowed):
                    warn(key,p,'unexpected target ID for current ABC configuration (coverage left blank)')
                incomplete=len(complete)!=len(local)
                row.update(gaze_status='unclosed' if incomplete else ('zero_events' if not local else 'ok'),
                           confirmed_count=len(local),complete_look_count=len(complete),
                           total_gaze_sec=None if incomplete else round(sum(l['duration_sec'] for l in complete),3),
                           unique_targets=len(targets),target_coverage=round(len(targets)/len(allowed),4) if allowed and targets.issubset(allowed) else None,
                           first_confirmed_sec=min((l['confirmed_elapsed_sec'] for l in local),default=None))
                if incomplete:
                    warn(key,p,'confirmed event without ended event; total duration unknown')
                looks.extend(local)
            except (ValueError,OSError,csv.Error) as e:
                row['gaze_status']='invalid'
                warn(key,p,str(e))
        # Only trials with an explicit result are used for condition summaries.
        row['include_in_result_analysis'] = row['result_status']=='recorded'
        row['include_in_gaze_analysis'] = row['include_in_result_analysis'] and row['gaze_status'] in ('ok','zero_events')
        summary.append(row)

    cols=['session_key','participant_id','condition','track_file','events_file','gaze_file','result_status','result','escape_time_sec','gaze_status','confirmed_count','complete_look_count','total_gaze_sec','unique_targets','target_coverage','first_confirmed_sec','include_in_result_analysis','include_in_gaze_analysis']
    write_csv(out/'integrated_session_summary.csv',cols,summary)
    look_cols=['session_key','session_id','participant_id','condition','look_id','target_id','confirmed_elapsed_sec','look_start_elapsed_sec','duration_sec','head_x','head_y','head_z','look_status']
    write_csv(out/'gaze_looks.csv',look_cols,looks)
    valid_keys={s['session_key'] for s in summary if s['include_in_gaze_analysis']}
    target_rows=[]
    for cond,n in [('B',16),('C',10)]:
        trials=[s for s in summary if s['condition']==cond and s['include_in_gaze_analysis']]
        for i in range(n):
            target=f'{cond}_Arrow_{i:02d}'
            ll=[l for l in looks if l['session_key'] in valid_keys and l['target_id']==target and l['condition']==cond]
            target_rows.append(dict(condition=cond,target_id=target,valid_trials=len(trials),
                                    confirmed_count=len(ll) if trials else None,
                                    trials_with_look=len({l['session_key'] for l in ll}) if trials else None,
                                    total_gaze_sec=round(sum(l['duration_sec'] for l in ll),3) if trials else None))
    write_csv(out/'gaze_target_summary.csv',['condition','target_id','valid_trials','confirmed_count','trials_with_look','total_gaze_sec'],target_rows)
    conditions=[]
    for cond in ('A','B','C'):
        rr=[s for s in summary if s['condition']==cond]
        valid=[s for s in rr if s['include_in_result_analysis']]
        goals=[s['escape_time_sec'] for s in valid if s['result']=='goal']
        gz=[s for s in rr if s['include_in_gaze_analysis']]
        conditions.append(dict(condition=cond,detected_trials=len(rr),recorded_results=len(valid),
                               goal_count=len(goals),goal_rate=len(goals)/len(valid) if valid else None,
                               mean_goal_time_sec=mean(goals) if goals else None,median_goal_time_sec=median(goals) if goals else None,
                               valid_gaze_trials=len(gz),mean_confirmed_count=mean(s['confirmed_count'] for s in gz) if gz else None,
                               mean_total_gaze_sec=mean(s['total_gaze_sec'] for s in gz) if gz else None))
    write_csv(out/'condition_summary.csv',['condition','detected_trials','recorded_results','goal_count','goal_rate','mean_goal_time_sec','median_goal_time_sec','valid_gaze_trials','mean_confirmed_count','mean_total_gaze_sec'],conditions)
    write_csv(out/'analysis_issues.csv',['session_key','file','issue'],issues)
    for s in summary:
        print(f"{s['session_key']} result={s['result_status']} gaze={s['gaze_status']} confirmed={s['confirmed_count']}")
    print(f'Sessions: {len(summary)} | Looks: {len(looks)} | Issues: {len(issues)}')
    print(f'Output: {out}')


if __name__=='__main__':
    main()
