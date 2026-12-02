"""QA-only outcome summaries from one Quest files snapshot and inventory v2.
Never selects research participants, pools different builds, or modifies input.
"""
import argparse
import csv
import math
import statistics
import subprocess
import sys
from collections import defaultdict, Counter
from pathlib import Path


def read_rows(path):
    with path.open(encoding='utf-8-sig', newline='') as f:
        return list(csv.DictReader(f))


def write_rows(path, fields, rows):
    with path.open('w', encoding='utf-8-sig', newline='') as f:
        w = csv.DictWriter(f, fieldnames=fields)
        w.writeheader()
        w.writerows(rows)


def fmt(x):
    return '' if x is None else f'{x:.6f}'


def mean(values):
    return fmt(statistics.mean(values)) if values else ''


def rate(n, d):
    return fmt(n / d) if d else ''


def main():
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--input', type=Path, required=True)
    ap.add_argument('--inventory-script', type=Path, required=True)
    ap.add_argument('--output', type=Path, required=True)
    args = ap.parse_args()
    root, inv, out = (p.resolve() for p in (args.input, args.inventory_script, args.output))
    if not (root / 'evacuation_results_v2.csv').is_file():
        ap.error('Input must be the single files directory with evacuation_results_v2.csv')
    if not inv.is_file() or inv.name != 'kazuya_step24_session_inventory_v2.py':
        ap.error('Specify the inventory v2 script from STEP 24-5')
    if out.exists() or out == root or root in out.parents:
        ap.error('Output must be a NEW directory outside input')
    inventory_out = out / 'Inventory'
    subprocess.run([sys.executable, str(inv), '--input', str(root), '--output', str(inventory_out)], check=True)
    catalog = read_rows(inventory_out / 'session_catalog.csv')
    issues = read_rows(inventory_out / 'inventory_issues.csv')
    errors = {r['session_key'] for r in issues if r['level'] == 'error'}
    if '' in errors:
        raise SystemExit('Unassigned inventory error: review Inventory/inventory_issues.csv before summarizing.')
    counts = Counter(r['session_key'] for r in catalog)
    if any(n != 1 for n in counts.values()):
        raise SystemExit('Duplicate catalog keys; no summary written.')
    warn = Counter(r['session_key'] for r in issues if r['level'] == 'warning')
    included, excluded = [], []
    groups = defaultdict(list)
    keys = ['session_key','result_source','participant_id','condition','build_id','session_type','result','escape_time_sec','status']
    for r in catalog:
        base = {k:r[k] for k in keys}
        reason = ''
        if r['result_source'] != 'v2':
            reason = 'legacy_or_missing_result'
        elif r['session_key'] in errors or r['status'] != 'basic_checks_ok':
            reason = 'inventory_review_required'
        elif r['condition'] not in ('A','B','C') or r['result'] not in ('goal','timeout','aborted') or not r['build_id'] or r['session_type'] not in ('development','production'):
            reason = 'invalid_or_unsupported_fields'
        else:
            try:
                t = float(r['escape_time_sec'])
                if not math.isfinite(t) or t < 0:
                    reason = 'invalid_elapsed_time'
            except ValueError:
                reason = 'invalid_elapsed_time'
        base.update(warning_count=warn[r['session_key']], analysis_scope='qa_only', research_eligible='no')
        if reason:
            excluded.append(dict(base, exclusion_reason=reason))
        else:
            included.append(base)
            groups[(r['build_id'],r['condition'])].append((r['result'],t,r['session_type']))
    summary = []
    for (build, cond), rs in sorted(groups.items()):
        n = len(rs)
        c = Counter(r[0] for r in rs)
        g, to, a = (c[k] for k in ('goal','timeout','aborted'))
        summary.append(dict(build_id=build, condition=cond, analysis_scope='qa_only',
            n_trials=n, n_development=sum(r[2]=='development' for r in rs),
            n_production_flag=sum(r[2]=='production' for r in rs),
            n_goal=g, n_timeout=to, n_aborted=a,
            goal_rate_non_aborted=rate(g,g+to), goal_fraction_all=rate(g,n),
            aborted_fraction_all=rate(a,n),
            mean_goal_time_sec=mean([r[1] for r in rs if r[0]=='goal']),
            mean_end_time_goal_timeout_sec=mean([r[1] for r in rs if r[0]!='aborted']),
            mean_end_time_all_sec=mean([r[1] for r in rs])))
    fields = keys + ['warning_count','analysis_scope','research_eligible']
    write_rows(out/'qa_session_outcomes.csv', fields, included)
    write_rows(out/'excluded_sessions.csv', fields+['exclusion_reason'], excluded)
    sf = ['build_id','condition','analysis_scope','n_trials','n_development','n_production_flag',
          'n_goal','n_timeout','n_aborted','goal_rate_non_aborted','goal_fraction_all','aborted_fraction_all',
          'mean_goal_time_sec','mean_end_time_goal_timeout_sec','mean_end_time_all_sec']
    write_rows(out/'qa_condition_outcomes.csv', sf, summary)
    print(f'QA included: {len(included)}; excluded: {len(excluded)}; research eligible: 0')
    for r in summary:
        print(f"{r['build_id']} {r['condition']}: goal={r['n_goal']}, timeout={r['n_timeout']}, aborted={r['n_aborted']}, mean goal={r['mean_goal_time_sec'] or 'N/A'} sec")
    print('Output:',out)


if __name__ == '__main__':
    main()
