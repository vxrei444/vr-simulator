"""PR #13 / #16 の軌跡CSVを条件別に集計するレビュー用ツール。

元の taiki_step8_all.py の機能（水平移動距離・迂回率・条件別平均）を維持し、
P00除外、入力/出力先の指定、欠損チェック、参加者数と試行回数の区別を追加。

使い方（スクリプトと同じ階層に EvacLogs/ がある場合）:
  py kazuya_step8_all_review.py
  py kazuya_step8_all_review.py --mode production
  py kazuya_step8_all_review.py --input-dir "C:\\...\\EvacLogs"

注意: 推奨経路はPR #13の暫定設定をそのまま踏襲しています。
そのため、迂回率は計算動作の確認用であり、本番の研究指標としては未検証です。
移動距離はUnityのワールド座標におけるX-Z平面上の距離です。
"""

from __future__ import annotations

import argparse
import re
from pathlib import Path

import numpy as np
import pandas as pd

# PR #13 の taiki_step8_all.py にある暫定推奨経路を変更せず使用。
RECOMMENDED = {
    "3F": [(12, 27), (5, 22), (-195, 22), (-205, 10)],
    "2F": [(-205, 10), (-215, 3), (-205, -2)],
    "1F": [(-205, -2), (-200, -15), (-169, -17), (-169, -28)],
}

# YYYYMMDD_HHMMSS_P00_B_track.csv というロガーの命名規則。
TRACK_NAME = re.compile(
    r"^\d{8}_\d{6}_(?P<participant>.+)_(?P<condition>[^_]+)_track\.csv$",
    re.IGNORECASE,
)

NEEDED_COLUMNS = ("t", "pos_x", "pos_z")


def recommended_distance() -> float:
    total = 0.0
    for points in RECOMMENDED.values():
        positions = np.asarray(points, dtype=float)
        total += float(np.hypot(np.diff(positions[:, 0]), np.diff(positions[:, 1])).sum())
    return total


def analyze_track(path: Path, participant: str, condition: str, rec_len: float) -> dict:
    df = pd.read_csv(path, encoding="utf-8-sig")
    missing = [col for col in NEEDED_COLUMNS if col not in df.columns]
    if missing:
        raise ValueError(f"必要な列がありません: {', '.join(missing)}")
    if len(df) < 2:
        raise ValueError("データが2行未満です")

    # 欠損や非数値を見逃して距離が誤算されないようにする。
    values = df.loc[:, list(NEEDED_COLUMNS)].apply(pd.to_numeric, errors="coerce")
    if not np.isfinite(values.to_numpy(dtype=float)).all():
        raise ValueError("t / pos_x / pos_z に欠損または数値以外があります")
    if (values["t"].diff().dropna() <= 0).any():
        raise ValueError("経過時間 t が単調増加していません")

    # 元コードと同じX-Z平面の軌跡長（高さYの変化は含めない）。
    actual_len = float(np.hypot(values["pos_x"].diff(), values["pos_z"].diff()).sum())
    elapsed = float(values["t"].iloc[-1])

    return {
        "ファイル": path.name,
        "協力者": participant,
        "条件": condition,
        "時間(秒)": round(elapsed, 1),
        "実際の距離": round(actual_len, 1),
        "迂回率": round(actual_len / rec_len, 2),
    }


def main() -> int:
    script_dir = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="避難軌跡CSVを集計する（PR #13/#16レビュー用）")
    parser.add_argument(
        "--mode", choices=("review", "production"), default="review",
        help="review: P00を含める / production: P00を除外する（既定: review）",
    )
    parser.add_argument(
        "--input-dir", type=Path, default=script_dir / "EvacLogs",
        help="軌跡CSVのフォルダ（既定: スクリプトと同じ場所のEvacLogs）",
    )
    parser.add_argument(
        "--output-dir", type=Path, default=None,
        help="集計CSVの出力先（既定: スクリプトと同じ場所のResults/<mode>）",
    )
    args = parser.parse_args()

    input_dir = args.input_dir.expanduser().resolve()
    output_dir = (
        args.output_dir.expanduser().resolve()
        if args.output_dir is not None
        else script_dir / "Results" / args.mode
    )

    if not input_dir.is_dir():
        print(f"[ERROR] 入力フォルダが存在しません: {input_dir}")
        return 1

    rec_len = recommended_distance()
    tracks = sorted(input_dir.glob("*_track.csv"))
    print(f"入力フォルダ: {input_dir}")
    print(f"集計モード: {args.mode}（{'P00を除外' if args.mode == 'production' else 'P00を含む'}）")
    print(f"検出した軌跡CSV: {len(tracks)}件")

    results: list[dict] = []
    excluded = 0
    skipped = 0
    for path in tracks:
        match = TRACK_NAME.fullmatch(path.name)
        if match is None:
            print(f"[SKIP] ファイル名が命名規則に一致しません: {path.name}")
            skipped += 1
            continue

        participant = match.group("participant")
        condition = match.group("condition").upper()
        if args.mode == "production" and participant.upper() == "P00":
            excluded += 1
            continue

        try:
            results.append(analyze_track(path, participant, condition, rec_len))
        except (OSError, ValueError, UnicodeError, pd.errors.ParserError) as exc:
            print(f"[SKIP] {path.name}: {exc}")
            skipped += 1

    print(f"集計対象: {len(results)}件 / P00除外: {excluded}件 / エラー等で除外: {skipped}件")
    if not results:
        print("集計対象データがないため、出力CSVは作成・更新しません。")
        return 0

    result = pd.DataFrame(results)
    summary = (
        result.groupby("条件", sort=True)
        .agg(
            **{
                "時間(秒)": ("時間(秒)", "mean"),
                "実際の距離": ("実際の距離", "mean"),
                "迂回率": ("迂回率", "mean"),
                "人数": ("協力者", "nunique"),
                "試行回数": ("ファイル", "size"),
            }
        )
        .reset_index()
    )
    summary[["時間(秒)", "実際の距離", "迂回率"]] = summary[
        ["時間(秒)", "実際の距離", "迂回率"]
    ].round(2)

    output_dir.mkdir(parents=True, exist_ok=True)
    all_path = output_dir / "kazuya_all_results.csv"
    summary_path = output_dir / "kazuya_condition_summary.csv"
    result.to_csv(all_path, index=False, encoding="utf-8-sig")
    summary.to_csv(summary_path, index=False, encoding="utf-8-sig")

    print("\n【試行別の集計】")
    print(result.to_string(index=False))
    print("\n【条件別の集計】")
    print(summary.to_string(index=False))
    print(f"\n保存: {all_path}")
    print(f"保存: {summary_path}")
    print("\n[注意] 迂回率はPR #13の暫定推奨経路で計算しています。")
    print("[注意] 距離はUnityワールド座標の水平距離であり、実距離(m)とは限りません。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
