"""Read-only inventory and quality audit for ONE Quest snapshot; not a production selector."""
import argparse
import csv
import math
import re
from collections import defaultdict, Counter
from datetime import datetime
from pathlib import Path

KEY = r"\d{8}_\d{6}_P\d+_[A-Za-z0-9]+"
GAZE = re.compile(r"gaze(?:_raw)?_(P\d+)_([A-Za-z0-9]+)_(\d{8}_\d{6})_\d+_[0-9a-fA-F]+\.csv$")
TRACK = re.compile(r"(" + KEY + r")_(track|events)\.csv$")
META = re.compile(r"session_(" + KEY + r")\.csv$")
FIELDS = ("session_key", "result_source", "participant_id", "condition",
          "start_datetime", "result", "escape_time_sec", "session_type", "build_id",
          "track_file", "events_file", "metadata_file", "gaze_file", "raw_file",
          "track_rows", "duplicate_track_times", "raw_rows", "confirmed_rows",
          "status", "research_eligible")

def read_csv(path, required=()):
    with path.open(encoding="utf-8-sig", newline="") as f:
        reader = csv.DictReader(f)
        fields = reader.fieldnames or []
        if len(fields) != len(set(fields)) or not set(required).issubset(fields):
            raise ValueError("missing or duplicate CSV columns")
        rows = list(reader)
        if any(None in row or any(v is None for v in row.values()) for row in rows):
            raise ValueError("malformed CSV row")
        return rows

def result_key(row):
    dt = datetime.strptime(row["start_datetime"], "%Y-%m-%d %H:%M:%S")
    key = f'{dt:%Y%m%d_%H%M%S}_{row["participant_id"]}_{row["condition"]}'
    if not re.fullmatch(KEY, key):
        raise ValueError("invalid participant ID or condition")
    return key

def inventory(root, out):
    root, out = root.resolve(), out.resolve()
    if not root.is_dir() or not (root / "evacuation_results_v2.csv").is_file():
        raise SystemExit("Specify the single files directory containing evacuation_results_v2.csv")
    if out == root or root in out.parents or out.exists():
        raise SystemExit("Output must be a NEW folder outside the input folder")
    issues = []
    bad = set()
    def issue(key, level, message):
        issues.append({"session_key":key, "level":level, "message":message})
        if level == "error":
            bad.add(key)
    results = {"v2":defaultdict(list), "legacy":defaultdict(list)}
    common = ["start_datetime","participant_id","condition","result","escape_time_sec","goal_name"]
    for name, kind in [("evacuation_results_v2.csv","v2"),("evacuation_results.csv","legacy")]:
        p = root / name
        if not p.exists():
            issue("", "warning", f"missing {name}")
            continue
        extra = ["session_key","session_type","build_id","scene_name"] if kind == "v2" else []
        for r in read_csv(p, common+extra):
            try:
                key = result_key(r)
                if kind == "v2" and r["session_key"] != key:
                    issue(r["session_key"], "error", "result key disagrees with datetime/ID/condition")
                    key = r["session_key"]
                results[kind][key].append(r)
                if r["result"] not in ("goal","timeout","aborted"):
                    issue(key,"error","unknown result")
                if not math.isfinite(float(r["escape_time_sec"])) or float(r["escape_time_sec"]) < 0:
                    issue(key,"error","invalid elapsed time")
            except (ValueError, KeyError) as e:
                issue(r.get("session_key",""),"error",f"result row: {e}")
    files = defaultdict(lambda: defaultdict(list))
    for folder, kinds in [("EvacLogs",("track","events")),("SessionMetadata",("metadata",)),
                          ("Logs",("gaze",)),("GazeRaw",("raw",))]:
        for p in sorted((root / folder).glob("*.csv")):
            if folder == "EvacLogs":
                m = TRACK.fullmatch(p.name)
                if not m:
                    if not p.name.startswith("perf_"):
                        issue("","warning",f"unrecognized: {p.relative_to(root)}")
                    continue
                key, kind = m.groups()
            elif folder == "SessionMetadata":
                m = META.fullmatch(p.name)
                if not m:
                    issue("","warning",f"unrecognized: {p.relative_to(root)}")
                    continue
                key, kind = m[1], "metadata"
            else:
                m = GAZE.fullmatch(p.name)
                if not m:
                    issue("","warning",f"unrecognized: {p.relative_to(root)}")
                    continue
                key, kind = f"{m[3]}_{m[1]}_{m[2]}", kinds[0]
            files[key][kind].append(p)

    # Candidate matches only: never silently merge different session keys.
    for key in sorted(set(files) - (set(results["v2"]) | set(results["legacy"]))):
        m = re.fullmatch(r"(\d{8}_\d{6})_(P\d+_[A-Za-z0-9]+)", key)
        if not m:
            continue
        dt = datetime.strptime(m[1], "%Y%m%d_%H%M%S")
        for k in sorted(set(results["v2"]) | set(results["legacy"])):
            q = re.fullmatch(r"(\d{8}_\d{6})_(P\d+_[A-Za-z0-9]+)", k)
            if q and q[2] == m[2] and abs((datetime.strptime(q[1], "%Y%m%d_%H%M%S") - dt).total_seconds()) <= 2:
                issue(key, "warning", f"possible time-shifted match: {k}; do not auto-merge")
    catalog = []
    for key in sorted(set(results["v2"]) | set(results["legacy"]) | set(files)):
        v, old = results["v2"][key], results["legacy"][key]
        for label, records in (("v2",v),("legacy",old)):
            if len(records)>1:
                issue(key,"error",f"duplicate {label} results ({len(records)})")
        r = (v or old or [{}])[0]
        source = "v2" if v else "legacy" if old else "missing"
        row = {f:r.get(f,"") for f in FIELDS}
        row.update(session_key=key,result_source=source,research_eligible="no")
        if not v and not old:
            issue(key,"error","no completed result; incomplete or orphan session")
        if v:
            if r.get("session_type") not in ("development","production") or not r.get("build_id"):
                issue(key,"error","invalid mode or missing build ID")
            if r.get("result") == "aborted":
                if old:
                    issue(key,"error","aborted should not have legacy result")
            elif not old:
                issue(key,"error","missing corresponding legacy result")
            else:
                try:
                    same_time = abs(float(r["escape_time_sec"])-float(old[0]["escape_time_sec"])) <= .001
                except ValueError:
                    same_time = False
                if not same_time or any(r.get(f)!=old[0].get(f) for f in common if f!="escape_time_sec"):
                    issue(key,"error","v2 and legacy result disagree")
        if source == "legacy":
            row["session_type"] = "unknown_legacy"
        gaze_pairs = {}
        raw_pairs = {}
        for kind in ("track","events","metadata","gaze","raw"):
            paths = files[key][kind]
            row[kind+"_file"] = "|".join(p.relative_to(root).as_posix() for p in paths)
            if len(paths)>1:
                issue(key,"error",f"multiple {kind} files")
                continue
            if not paths:
                if v or kind in ("track","events"):
                    issue(key,"error" if v else "warning",f"missing {kind}")
                continue
            try:
                if kind == "metadata":
                    rr = read_csv(paths[0], ["session_key","participant_id","condition","session_type","build_id"])
                    if len(rr)!=1 or rr[0]["session_key"]!=key:
                        issue(key,"error","metadata row count/key mismatch")
                    elif v and any(rr[0][f]!=r[f] for f in ("participant_id","condition","session_type","build_id")):
                        issue(key,"error","metadata and v2 disagree")
                elif kind == "track":
                    rr = read_csv(paths[0], ["t","pos_x","pos_y","pos_z"])
                    times = [float(x["t"]) for x in rr]
                    row["track_rows"] = len(times)
                    row["duplicate_track_times"] = len(times)-len(set(times))
                    if any(not math.isfinite(float(x[f])) for x in rr for f in ("pos_x","pos_y","pos_z")):
                        issue(key,"error","nonfinite track position")
                    if not times or any(not math.isfinite(t) for t in times) or any(b<a for a,b in zip(times,times[1:])):
                        issue(key,"error","empty, nonfinite or unordered track times")
                    elif r and abs(times[-1]-float(r["escape_time_sec"]))>.002:
                        issue(key,"error" if v else "warning","track last time disagrees with result")
                    if row["duplicate_track_times"]:
                        issue(key,"warning","duplicate track time; review before deduplication")
                    positions = [tuple(float(x[f]) for f in ("pos_x","pos_y","pos_z")) for x in rr]
                    extreme = [i+2 for i,p in enumerate(positions) if any(abs(v)>1000 for v in p)]
                    if extreme:
                        issue(key,"error",f"gross coordinate outlier: {len(extreme)} rows; first CSV line {extreme[0]} (abs > 1000 units)")
                    jumps, conflicts, seen = [], [], {}
                    for i,(t,p) in enumerate(zip(times,positions)):
                        if t in seen and p != seen[t]:
                            conflicts.append(i+2)
                        seen[t] = p
                        if i and math.dist(p,positions[i-1]) > 20:
                            jumps.append(i+2)
                    if conflicts:
                        issue(key,"error",f"conflicting positions at same time: {len(conflicts)} rows; first CSV line {conflicts[0]}")
                    if jumps:
                        issue(key,"warning",f"3D sample jump > 20 Unity units: {len(jumps)} rows; first CSV line {jumps[0]}; inspect before analysis")
                elif kind == "events":
                    rr = read_csv(paths[0], ["t","event","id"])
                    ends = [x for x in rr if x["event"]=="session_end"]
                    if v and (len(ends)!=1 or ends[0]["id"]!=r["result"] or not math.isfinite(float(ends[0]["t"])) or abs(float(ends[0]["t"])-float(r["escape_time_sec"]))>.002):
                        issue(key,"error","session_end missing or disagrees with result")
                else:
                    required = ["session_key","threshold_confirmed","end_reason","look_duration_sec"] if kind=="raw" else ["event_type","participant_id","condition"] + (["session_key"] if v else [])
                    rr = read_csv(paths[0], required)
                    if any("session_key" in x and x["session_key"]!=key for x in rr):
                        issue(key,"error",f"{kind} row key mismatch")
                    if kind=="gaze" and not v and rr and "session_key" not in rr[0]:
                        issue(key,"warning","legacy gaze has no embedded session key; filename match only")
                    if kind == "gaze":
                        looks = defaultdict(list)
                        for x in rr:
                            ident = (x["session_id"], x["look_id"], x["target_id"])
                            looks[ident].append(x)
                        for ident, events in looks.items():
                            event_counts = Counter(x["event_type"] for x in events)
                            if event_counts != {"confirmed":1,"ended":1}:
                                issue(key,"error",f"gaze event pair incomplete/duplicate: {ident}")
                                continue
                            ended = next(x for x in events if x["event_type"]=="ended")
                            gaze_pairs[ident] = float(ended["look_duration_sec"])
                    if kind == "raw":
                        for x in rr:
                            ident = (x["session_id"],x["look_id"],x["target_id"])
                            if x["threshold_confirmed"]=="1":
                                if ident in raw_pairs:
                                    issue(key,"error",f"duplicate confirmed raw look: {ident}")
                                raw_pairs[ident] = float(x["look_duration_sec"])
                        row["raw_rows"]=len(rr)
                        row["confirmed_rows"]=sum(x["threshold_confirmed"]=="1" for x in rr)
                        if any(x["threshold_confirmed"] not in ("0","1") or not math.isfinite(float(x["look_duration_sec"])) or float(x["look_duration_sec"])<0 for x in rr):
                            issue(key,"error","invalid raw gaze interval")
            except (ValueError, OSError, KeyError) as e:
                issue(key,"error",f"{kind}: {e}")
        if v and files[key]["gaze"] and files[key]["raw"]:
            if gaze_pairs.keys() != raw_pairs.keys():
                issue(key,"error","confirmed raw and legacy gaze look identities disagree")
            elif any(not math.isfinite(gaze_pairs[k]) or not math.isfinite(raw_pairs[k]) or abs(gaze_pairs[k]-raw_pairs[k])>.002 for k in raw_pairs):
                issue(key,"error","confirmed raw and legacy gaze durations disagree")
        row["status"]="review_required" if key in bad else "legacy_review" if source=="legacy" else "basic_checks_ok"
        catalog.append(row)
    out.mkdir(parents=True,exist_ok=False)
    for name, rows, fields in [("session_catalog.csv",catalog,FIELDS),("inventory_issues.csv",issues,("session_key","level","message"))]:
        with (out/name).open("w",encoding="utf-8-sig",newline="") as f:
            w=csv.DictWriter(f,fieldnames=fields)
            w.writeheader()
            w.writerows(rows)
    print("Sessions:",len(catalog),dict(Counter(x["result_source"] for x in catalog)))
    print("V2 modes:",dict(Counter(x["session_type"] for x in catalog if x["result_source"]=="v2")))
    print("V2 outcomes:",dict(Counter(x["result"] for x in catalog if x["result_source"]=="v2")))
    print("Issues:",dict(Counter(x["level"] for x in issues)))
    print("Research eligible: 0 (all rows require separate enrollment review)")
    print("Output:",out)

if __name__ == "__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input",type=Path,required=True)
    parser.add_argument("--output",type=Path,required=True)
    args=parser.parse_args()
    inventory(args.input,args.output)
