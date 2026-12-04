import argparse
import colorsys
import glob
import hashlib
import os

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.lines import Line2D
import numpy as np
import pandas as pd

# ---------- 設定 ----------
GOAL_X, GOAL_Z = -168.7, -23.7      # 屋外出口の位置
TIME_LIMIT = 300.0                  # 制限時間 [秒]
DT = 0.5                            # 共通時刻の刻み [秒]
RESULTS_FILENAME = "evacuation_results_v2.csv"
TARGET_SESSION_TYPE = "production"  # この session_type の試行だけを解析する
EXCLUDE_SESSION_KEYS = set()        # 常に除外する Session Key(コマンドの --exclude-key でも追加できる)
DEFAULT_FOLDER = os.path.join(
    os.path.expanduser("~"), "AppData", "LocalLow",
    "DefaultCompany", "VRsimulator", "EvacLogs",
)
# results v2 の列名の候補(小文字・空白とハイフンは _ にそろえて比較)。実際の列名に合わせて編集できる。
COLUMN_ALIASES = {
    "session_type": ["session_type"],
    "session_key": ["session_key", "sessionkey"],
    "result": ["result"],
    "participant": ["participant_id", "participant", "player_id", "pid"],
    "condition": ["condition", "condition_name"],
    "track_file": ["track_file", "track_csv", "track_path", "track_filename", "track_file_name"],
}
# result の値 → 内部の分類
RESULT_MAP = {
    "goal": "goal",
    "timeout": "timeout",
    "aborted": "aborted", "giveup": "aborted", "give_up": "aborted",
}
RESULT_LABEL = {"goal": "goal", "timeout": "時間切れ", "aborted": "中断(GiveUp)"}
# 条件名 -> 色。ここに書いた条件は常に同じ色になる。未登録の条件は名前から自動で決まる。
CONDITION_COLORS = {
    "A": "#7f7f7f",
    "B": "#1f77b4",
    "C": "#2ca02c",
    "D": "#d62728",
}


def kenshin_setup_font():
    """日本語フォント(Yu Gothic)を設定。無ければ他の日本語フォントにフォールバック。"""
    plt.rcParams["font.family"] = "sans-serif"
    plt.rcParams["font.sans-serif"] = [
        "Yu Gothic", "Meiryo", "MS Gothic", "Hiragino Sans", "Noto Sans CJK JP",
        "IPAexGothic", "DejaVu Sans",
    ]
    plt.rcParams["axes.unicode_minus"] = False


def kenshin_color_for(cond):
    """条件名から色を固定で決める(条件数が変わっても入れ替わらない)。"""
    if cond in CONDITION_COLORS:
        return CONDITION_COLORS[cond]
    h = int(hashlib.md5(cond.encode("utf-8")).hexdigest(), 16)
    r, g, b = colorsys.hsv_to_rgb((h % 360) / 360.0, 0.75, 0.80)
    return (r, g, b)


def kenshin_norm(name):
    return str(name).strip().lower().replace(" ", "_").replace("-", "_")


def kenshin_parse_filename(path):
    """ファイル名から (協力者ID, 条件名) を取り出す。形式に合わなければ None。"""
    stem = os.path.splitext(os.path.basename(path))[0]   # ..._track
    parts = stem.split("_")
    if len(parts) < 5 or parts[-1] != "track":
        return None
    return parts[2], "_".join(parts[3:-1])


# ---------- results v2 ----------
def kenshin_load_results(path):
    """evacuation_results_v2.csv を読み、(DataFrame, 列名の対応表) を返す。"""
    if not os.path.exists(path):
        raise SystemExit(f"結果CSVが見つかりません: {path}\n(--results で場所を指定できます)")
    res = pd.read_csv(path, encoding="utf-8-sig", dtype=str)
    res = res.apply(lambda s: s.str.strip())
    norm = {kenshin_norm(c): c for c in res.columns}
    cols = {k: next((norm[a] for a in al if a in norm), None) for k, al in COLUMN_ALIASES.items()}
    missing = [k for k in ("session_type", "result") if cols[k] is None]
    if missing:
        raise SystemExit(f"結果CSVに必要な列が見つかりません: {missing}\n"
                         f"実際の列名: {list(res.columns)}\n"
                         f"→ COLUMN_ALIASES を実際の列名に合わせてください。")
    return res, cols


def kenshin_link_tracks(infos, res, cols):
    """track.csv 1本ごとに、結果CSVの対応する行(index)を返す辞書 {path: index}。

    ・track_file 列があれば、そのファイル名で対応づける。
    ・無ければ (協力者ID, 条件) が同じ行と、ファイル名の日時順/行の順で1対1に対応づける。
    """
    links = {}
    if cols["track_file"]:
        lut = {}
        for idx, v in res[cols["track_file"]].items():
            if isinstance(v, str) and v:
                lut.setdefault(os.path.basename(v.replace("\\", "/")), idx)
        for info in infos:
            idx = lut.get(info["name"])
            if idx is not None:
                links[info["path"]] = idx
            else:
                print(f"[skip] 結果CSVに対応する行がありません: {info['name']}")
        return links

    pcol, ccol = cols["participant"], cols["condition"]
    if not (pcol and ccol):
        raise SystemExit("結果CSVに track_file 列も 協力者ID/条件の列も見つかりません。\n"
                         f"実際の列名: {list(res.columns)}\n→ COLUMN_ALIASES を合わせてください。")
    groups = {}
    for info in infos:
        groups.setdefault((info["pid"], info["cond"]), []).append(info)
    for (pid, cond), group in groups.items():
        rows = res[(res[pcol] == pid) & (res[ccol] == cond)]
        group = sorted(group, key=lambda i: i["name"])
        if len(rows) != len(group):
            print(f"[skip] 結果CSVと本数が合いません ({pid}, {cond}): track {len(group)}本 / 結果 {len(rows)}行")
            continue
        for info, idx in zip(group, rows.index):
            links[info["path"]] = idx
    return links


# ---------- track.csv ----------
def kenshin_add_dist(df):
    """ゴールまでの XZ 平面上の直線距離の列 dist を追加する(経路距離に差し替えるときはここだけ変える)。"""
    df = df.copy()
    df["dist"] = np.sqrt((df["pos_x"] - GOAL_X) ** 2 + (df["pos_z"] - GOAL_Z) ** 2)
    return df


def kenshin_read_track(path):
    """track.csv を読む。同一時刻の重複行は平均して1行にまとめる。(df, まとめた行数) を返す。"""
    df = pd.read_csv(path, encoding="utf-8-sig")
    df = df[["t", "pos_x", "pos_y", "pos_z"]].apply(pd.to_numeric, errors="coerce").dropna()
    n_before = len(df)
    df = df.sort_values("t", kind="stable").groupby("t", as_index=False).mean()
    return kenshin_add_dist(df), n_before - len(df)


def kenshin_load_tracks(folder, results_path, session_type, exclude_keys):
    """条件を満たす試行を読み込んで、試行ごとの辞書のリストを返す。"""
    paths = sorted(glob.glob(os.path.join(folder, "*_track.csv")))
    if not paths:
        raise SystemExit(f"CSVが見つかりません: {folder}")
    res, cols = kenshin_load_results(results_path)
    if exclude_keys and cols["session_key"] is None:
        raise SystemExit("--exclude-key を使うには結果CSVに Session Key の列が必要です。\n"
                         f"実際の列名: {list(res.columns)}")

    infos = []
    for p in paths:
        parsed = kenshin_parse_filename(p)
        if parsed is None:
            print(f"[skip] ファイル名の形式が違います: {os.path.basename(p)}")
            continue
        infos.append({"path": p, "name": os.path.basename(p), "pid": parsed[0], "cond": parsed[1]})
    links = kenshin_link_tracks(infos, res, cols)

    records, n_type, n_key, n_other = [], 0, 0, 0
    for info in infos:
        idx = links.get(info["path"])
        if idx is None:
            continue
        row = res.loc[idx]
        if str(row[cols["session_type"]]).lower() != session_type.lower():
            n_type += 1
            continue
        key = row[cols["session_key"]] if cols["session_key"] else None
        if key in exclude_keys:
            n_key += 1
            continue
        result = RESULT_MAP.get(kenshin_norm(row[cols["result"]]))
        if result is None:
            print(f"[skip] result の値が不明です({row[cols['result']]!r}): {info['name']}")
            n_other += 1
            continue
        try:
            df, n_dup = kenshin_read_track(info["path"])
        except Exception as e:
            print(f"[skip] 読み込み失敗 {info['name']}: {e}")
            continue
        if len(df) < 2:
            print(f"[skip] 行数不足: {info['name']}")
            continue
        if n_dup:
            print(f"[info] 同一時刻の重複 {n_dup} 行を平均にまとめました: {info['name']}")
        records.append({
            "pid": info["pid"], "cond": info["cond"], "file": info["name"],
            "key": key, "result": result,
            "t": df["t"].to_numpy(float), "dist": df["dist"].to_numpy(float),
        })
    print(f"読み込み: track {len(paths)}本 → 解析対象 {len(records)}試行 "
          f"(session_type が {session_type} 以外: {n_type}, Session Key で除外: {n_key}, result 不明: {n_other})")
    if not records:
        raise SystemExit("解析対象の試行がありません。")
    return records


# ---------- 集計 ----------
def kenshin_resample(records):
    """共通時刻(0, 0.5, ...)に補間する。goal は終了後 0、時間切れは最後の距離のまま、中断は終了後 NaN。"""
    t_max = max(r["t"][-1] for r in records)
    grid = np.arange(0, t_max + DT / 2, DT)
    for r in records:
        t, d = r["t"], r["dist"]
        y = np.interp(grid, t, d)
        after = grid > t[-1]
        if r["result"] == "goal":
            y[after] = 0.0
        elif r["result"] == "timeout":
            y[after] = d[-1]
        else:
            y[after] = np.nan
        r["y"] = y
        r["t_end"] = t[-1]
    return grid


def kenshin_summarize(records):
    """条件ごとに、人数・試行数・結果の内訳・平均脱出時間・平均/標準誤差を計算する。"""
    stats = {}
    for c in sorted({r["cond"] for r in records}):
        rs = [r for r in records if r["cond"] == c]
        done = [r for r in rs if r["result"] in ("goal", "timeout")]   # 平均に使う(中断は除く)
        goal = [r for r in rs if r["result"] == "goal"]
        # 協力者ごとに平均 → 協力者間で平均(同じ人の複数試行を別人として数えない)
        per_person = {}
        for r in done:
            per_person.setdefault(r["pid"], []).append(r["y"])
        ys = np.array([np.mean(v, axis=0) for v in per_person.values()]) if per_person else None
        n = 0 if ys is None else ys.shape[0]
        stats[c] = {
            "persons_all": len({r["pid"] for r in rs}),
            "trials_all": len(rs),
            "n_goal": len(goal),
            "n_timeout": sum(r["result"] == "timeout" for r in rs),
            "n_abort": sum(r["result"] == "aborted" for r in rs),
            "n": n,                       # 平均に使った人数
            "k": len(done),               # 平均に使った試行数
            "mean": ys.mean(axis=0) if n else None,
            "se": ys.std(axis=0, ddof=1) / np.sqrt(n) if n > 1 else None,
            "goal_time": float(np.mean([r["t_end"] for r in goal])) if goal else np.nan,
            "all_time": float(np.mean([r["t_end"] for r in rs])),
        }
    return stats


def kenshin_plot(records, grid, stats, out_path):
    kenshin_setup_font()
    fig, ax = plt.subplots(figsize=(10, 6.2))
    for c, s in stats.items():
        color = kenshin_color_for(c)
        for r in records:
            if r["cond"] != c:
                continue
            if r["result"] == "aborted":
                ax.plot(grid, r["y"], color=color, lw=1.0, ls="--", alpha=0.6)
                ok = ~np.isnan(r["y"])
                ax.plot(grid[ok][-1], r["y"][ok][-1], marker="x", color=color, ms=7, mew=2)
            else:
                ax.plot(grid, r["y"], color=color, lw=0.8, alpha=0.3)
        if s["mean"] is None:
            continue
        if s["se"] is not None:
            ax.fill_between(grid, s["mean"] - s["se"], s["mean"] + s["se"],
                            color=color, alpha=0.2, linewidth=0)
        ax.plot(grid, s["mean"], color=color, lw=3,
                label=f"{c} (人数 n={s['n']}, 試行 {s['k']})")
    handles, _ = ax.get_legend_handles_labels()
    if any(s["n_abort"] for s in stats.values()):
        handles.append(Line2D([0], [0], color="gray", ls="--", marker="x",
                              label="中断(GiveUp)の試行(平均に含めない)"))
    ax.set_xlabel("経過時間 [秒]")
    ax.set_ylabel("ゴールまでの直線距離(XZ平面) [Unity単位]")
    ax.set_title("条件ごとのゴールまでの距離の推移(XZ平面上の直線距離・平均±標準誤差)")
    ax.set_xlim(0, grid[-1])
    ax.set_ylim(bottom=0)
    ax.grid(alpha=0.3)
    ax.legend(handles=handles, title="条件", loc="best")
    fig.text(0.01, 0.012,
             "注: 距離は階段や壁を考慮した経路距離ではなく、XZ平面上の直線距離。"
             "3Fから東の階段へ向かう間は一時的に増える(建物構造のため)。\n"
             "平均と帯は、協力者ごとに平均してから算出(goal と時間切れのみ)。1単位は約0.29m",
             fontsize=8, color="gray")
    fig.tight_layout(rect=(0, 0.06, 1, 1))
    fig.savefig(out_path, dpi=200)
    plt.close(fig)


def kenshin_print_table(stats):
    rows = []
    for c, s in stats.items():
        rows.append({
            "条件": c, "人数": s["persons_all"], "試行数": s["trials_all"],
            "goal": s["n_goal"], "時間切れ": s["n_timeout"], "中断": s["n_abort"],
            "goal平均脱出時間[秒]": "-" if np.isnan(s["goal_time"]) else f"{s['goal_time']:.1f}",
            "全試行平均終了時間[秒]": f"{s['all_time']:.1f}",
        })
    with pd.option_context("display.unicode.east_asian_width", True, "display.width", 200):
        print(pd.DataFrame(rows).to_string(index=False))
    print("※ goal平均脱出時間は goal の試行だけの平均。全試行平均終了時間は時間切れ・中断も含む。")


def kenshin_default_out():
    """出力先: スクリプトと同じフォルダ。Jupyterなど __file__ が無い場合はカレントフォルダ。"""
    try:
        base = os.path.dirname(os.path.abspath(__file__))
    except NameError:
        base = os.getcwd()
    return os.path.join(base, "distance_timeseries.png")


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--folder", default=DEFAULT_FOLDER)
    ap.add_argument("--results", default=None, help=f"既定: <folder>/{RESULTS_FILENAME}")
    ap.add_argument("--out", default=kenshin_default_out())
    ap.add_argument("--session-type", default=TARGET_SESSION_TYPE)
    ap.add_argument("--exclude-key", action="append", default=[],
                    help="除外する Session Key(複数回指定可)")
    # Jupyterが渡す余計な引数(-f ...)を無視するため parse_known_args を使う
    args, _ = ap.parse_known_args(argv)

    results_path = args.results or os.path.join(args.folder, RESULTS_FILENAME)
    exclude = set(EXCLUDE_SESSION_KEYS) | set(args.exclude_key)
    records = kenshin_load_tracks(args.folder, results_path, args.session_type, exclude)
    grid = kenshin_resample(records)
    stats = kenshin_summarize(records)
    kenshin_plot(records, grid, stats, args.out)
    kenshin_print_table(stats)
    print(f"保存しました: {args.out}")


if __name__ == "__main__":
    main()
