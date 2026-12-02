# Minimum evacuation analysis (STEP 24-8 / 24-9 / 24-10)

Python 3.10+ and matplotlib. All scripts must be in the same directory. Input is one cumulative Quest `files` snapshot, not a directory containing multiple backups. The source CSVs are read-only. Output must be a new directory outside input.

```powershell
py -m pip install matplotlib
py kazuya_final_analysis.py --input "C:\path\files" --output "C:\path\new_output"
```

Default mode is QA only: includes valid v2 development and mock production trials, excludes legacy and inventory errors. All original results and logs should be retained separately. Do not interpret QA comparisons as experimental effects.

Outputs: `session_metrics.csv`, `condition_outcomes.csv`, `condition_behavior_by_outcome.csv`, `excluded_sessions.csv`, `metric_issues.csv`, `Inventory/`, per-trial trajectory/height figures and a build-specific comparison figure. Missing or invalid metrics are blank, not zero. Condition A gaze is not applicable; B/C header-only valid raw files represent zero detected intervals, not proof of no visual attention. Gaze is head direction, not eye tracking. Raw intervals include sub-three-second detections; confirmed duration is full length of each confirmed interval. Counts/means are by trial, not independent subjects. Outcome metrics separate goal, timeout, aborted. Behavior summaries are separated by outcome and build. `n_distinct_ids` is not necessarily number of people in QA.

Distances are head trajectory in Unity world units. XZ distance is sum of horizontal sample-to-sample distance; 3D includes vertical head movement. Identical-position duplicate samples at the same time are collapsed in memory only. Unordered samples, conflicting coordinates, >20-unit jumps and >0.5-s gaps cause motion metrics to be withheld. Low-motion duration is provisional: consecutive intervals with horizontal speed <=0.36 Unity units/s for >=1 s, counted across observed track time only. This is not a validated physical stopping/hesitation measure. No shortest path, detour ratio, or validated floor assignment is produced. No physical metre conversion assumed.

Formal analysis: explicitly prepare an approved CSV with columns `build_id,session_key` from the actual participant/session registry (one row per approved trial). `--research-allowlist path.csv` requires v2 production, non-P00, and excludes known mock `20261202_155740_P01_B`; QA data must never be approved. This is an explicit technical selection gate, not proof of consent or study validity. Check all exclusions, metric issues, repeated participants, build comparability and study protocol before interpreting outputs. If any approved session is excluded or has a metric issue, the program exits nonzero after saving diagnostic outputs. Review those, not final research results. No inference tests are implemented.

Existing `kazuya_step24_outcome_summary.py` is included unchanged as a QA-only standalone reference; it is not needed to run the integrated script. Existing Step7–10 are unchanged and not needed for this minimum workflow.
