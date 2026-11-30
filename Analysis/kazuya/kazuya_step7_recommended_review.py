#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""PR #13 step7 のレビュー用改善版。元の taiki_step7_recommended.py は変更しない。

既定の構成:
    このファイルがあるフォルダ/
        EvacLogs/YYYYMMDD_HHMMSS_P00_A_track.csv
        maps_A/map_1F.png, map_2F.png, map_3F.png, map_info.csv
    出力: Results/review/kazuya_recommended_A_<日時>_<参加者>.png

例:
    py kazuya_step7_recommended_review.py
    py kazuya_step7_recommended_review.py --no-show
    py kazuya_step7_recommended_review.py --participant P01
    py kazuya_step7_recommended_review.py --file C:\\path\\to\\20261129_152501_P00_A_track.csv
"""

from __future__ import annotations

import argparse
import csv
import re
import sys
from pathlib import Path

import matplotlib.pyplot as plt
import numpy as np
import pandas as pd

# PR #13 の推奨経路を変更せず継承（x, z）: 暫定値
RECOMMENDED = {
    "3F": [(12, 27), (5, 22), (-195, 22), (-205, 10)],
    "2F": [(-205, 10), (-215, 3), (-205, -2)],
    "1F": [(-205, -2), (-200, -15), (-169, -17), (-169, -28)],
}
# PR #13 の炎の位置を変更せず継承
FIRES = {"1F": [(-83.6, 21.4)]}
FLOORS = ("3F", "2F", "1F")
FLOOR_BINS = [-100, 12, 25, 100]  # PR #13 の暫定階分類。Body=None なら head の高さ
DEFAULT_EXTENT = (-230.0, 70.0, -60.0, 60.0)
CSV_NAME = re.compile(
    r"^(?P<date>\d{8})_(?P<clock>\d{6})_(?P<participant>P\d+)_(?P<condition>[A-D])_track\.csv$",
    flags=re.IGNORECASE,
)


def parse_args() -> argparse.Namespace:
    root = Path(__file__).resolve().parent
    parser = argparse.ArgumentParser(description="PR #13 の条件A軌跡・推奨経路を見取り図に重ねるレビュー用ツール")
    parser.add_argument("--input-dir", type=Path, default=root / "EvacLogs", help="Quest 3から回収したCSVのフォルダ")
    parser.add_argument("--maps-dir", type=Path, default=root / "maps_A", help="条件Aの見取り図のフォルダ")
    parser.add_argument("--output-dir", type=Path, default=root / "Results" / "review", help="画像の出力先")
    parser.add_argument("--participant", default="P00", help="自動選択時の参加者ID（既定: P00）")
    parser.add_argument("--file", type=Path, help="CSVファイルを直接指定（未指定なら条件Aの最新ファイル）")
    parser.add_argument("--no-show", action="store_true", help="画像を保存するだけでウィンドウを表示しない")
    parser.add_argument("--dpi", type=int, default=200, help="PNG出力解像度（既定: 200）")
    return parser.parse_args()


def select_csv(args: argparse.Namespace) -> tuple[Path, re.Match[str]]:
    if args.file is not None:
        path = args.file.expanduser().resolve()
        if not path.is_file():
            raise FileNotFoundError(f"指定されたCSVがありません: {path}")
        match = CSV_NAME.fullmatch(path.name)
        if not match or match.group("condition").upper() != "A":
            raise ValueError("このスクリプトは条件A専用です。YYYYMMDD_HHMMSS_P00_A_track.csv 形式のファイルを指定してください。")
        return path, match

    folder = args.input_dir.expanduser().resolve()
    if not folder.is_dir():
        raise FileNotFoundError(f"入力フォルダがありません: {folder}")
    participant = args.participant.upper()
    matches = []
    for path in folder.glob("*_track.csv"):
        found = CSV_NAME.fullmatch(path.name)
        if found and found.group("condition").upper() == "A" and found.group("participant").upper() == participant:
            matches.append((path, found))
    if not matches:
        raise FileNotFoundError(f"条件A・参加者{participant}の軌跡CSVがありません: {folder}")
    # ファイル名の日時順で選択（YYYYMMDD_HHMMSS）
    return max(matches, key=lambda pair: pair[0].name)


def read_map_extent(maps_dir: Path) -> dict[str, tuple[float, float, float, float]]:
    """map_info.csv の座標範囲を利用。なければPR #13の固定範囲を使う。"""
    meta = maps_dir / "map_info.csv"
    result = {floor: DEFAULT_EXTENT for floor in FLOORS}
    if not meta.exists():
        print(f"[注意] map_info.csv がないため、PR #13 の固定座標範囲を使用します: {meta}")
        return result

    with meta.open("r", encoding="utf-8-sig", newline="") as stream:
        for entry in csv.DictReader(stream):
            floor = (entry.get("floor") or "").strip()
            if floor in result:
                result[floor] = tuple(float(entry[key]) for key in ("x_min", "x_max", "z_min", "z_max"))
    return result


def read_trajectory(path: Path) -> pd.DataFrame:
    df = pd.read_csv(path, encoding="utf-8-sig")
    required = ("t", "pos_x", "pos_y", "pos_z")
    missing = [col for col in required if col not in df.columns]
    if missing:
        raise ValueError(f"必要なCSV列がありません: {missing}")
    if df.empty:
        raise ValueError("軌跡CSVが空です")

    for col in required:
        df[col] = pd.to_numeric(df[col], errors="coerce")
    values = df[list(required)].to_numpy(dtype=float)
    if not np.isfinite(values).all():
        raise ValueError("時刻または座標に欠損・無効値があります")
    if (np.diff(df["t"].to_numpy(dtype=float)) <= 0).any():
        raise ValueError("時刻 t が増加していない箇所があります")

    df["floor"] = pd.cut(df["pos_y"], bins=FLOOR_BINS, labels=["1F", "2F", "3F"])
    out_of_range = int(df["floor"].isna().sum())
    if out_of_range:
        print(f"[注意] 階分類の対象外の行が {out_of_range} 件あります（Y座標の範囲を確認してください）")
    return df


def distances(df: pd.DataFrame) -> tuple[float, float, float]:
    # 元PRと同じ：階段の鉛直方向は含まない水平距離
    actual = float(np.hypot(df["pos_x"].diff(), df["pos_z"].diff()).sum())
    recommended = 0.0
    for points in RECOMMENDED.values():
        coords = np.asarray(points, dtype=float)
        recommended += float(np.hypot(np.diff(coords[:, 0]), np.diff(coords[:, 1])).sum())
    return actual, recommended, actual / recommended


def draw(
    df: pd.DataFrame,
    maps_dir: Path,
    output_path: Path,
    participant: str,
    actual: float,
    reference: float,
    ratio: float,
    show: bool,
    dpi: int,
) -> None:
    plt.rcParams["font.family"] = "Yu Gothic"  # Windowsに入っていれば日本語表示可能
    extents = read_map_extent(maps_dir)
    fig, axes = plt.subplots(3, 1, figsize=(12, 11))
    first, last = df.iloc[0], df.iloc[-1]
    xs, zs = df["pos_x"].to_numpy(), df["pos_z"].to_numpy()

    for ax, floor in zip(axes, FLOORS):
        image_file = maps_dir / f"map_{floor}.png"
        if not image_file.is_file():
            raise FileNotFoundError(f"見取り図が見つかりません: {image_file}")
        img = plt.imread(image_file)
        extent = extents[floor]
        ax.imshow(img, extent=extent, origin="upper", zorder=0)

        waypoints = np.asarray(RECOMMENDED[floor], dtype=float)
        ax.plot(waypoints[:, 0], waypoints[:, 1], color="limegreen", lw=2.5, ls="--", label="推奨経路（暫定）")

        # 元コードでは階ごとにフィルタした行を連結してしまう場合がある。
        # 他の階にいる区間をNaNにし、同じ階の離れた軌跡が直線で結ばれないようにする。
        mask = (df["floor"].astype(str) == floor).to_numpy()
        ax.plot(np.where(mask, xs, np.nan), np.where(mask, zs, np.nan), color="red", lw=1.8, label="記録された軌跡")

        if str(first["floor"]) == floor:
            ax.scatter([first["pos_x"]], [first["pos_z"]], color="dodgerblue", s=75, edgecolors="black", zorder=5, label="START")
        if str(last["floor"]) == floor:
            ax.scatter([last["pos_x"]], [last["pos_z"]], color="magenta", marker="*", s=160, edgecolors="black", zorder=5, label="GOAL")

        for x, z in FIRES.get(floor, []):
            ax.scatter([x], [z], marker="^", color="orangered", s=180, edgecolors="black", zorder=5, label="炎（暫定位置）")

        ax.set_title(f"{floor}（{int(mask.sum())}サンプル）")
        ax.set_xlim(extent[0], extent[1])
        ax.set_ylim(extent[2], extent[3])
        ax.set_xlabel("X（Unityワールド座標）")
        ax.set_ylabel("Z（Unityワールド座標）")
        ax.grid(alpha=0.15)

    # 複数階に散らばる凡例を1か所にまとめる
    entries: dict[str, object] = {}
    for ax in axes:
        handles, labels = ax.get_legend_handles_labels()
        for handle, label in zip(handles, labels):
            entries.setdefault(label, handle)
    fig.legend(entries.values(), entries.keys(), loc="lower center", ncol=5, fontsize=9, frameon=False)
    fig.suptitle(
        f"PR #13 見取り図＋実測軌跡（{participant}・条件A）\n"
        f"実際の水平距離 {actual:.1f} ／ 暫定推奨 {reference:.1f}（参考迂回率 {ratio:.2f}）",
        fontsize=13,
    )
    fig.subplots_adjust(top=0.89, bottom=0.075, hspace=0.54)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fig.savefig(output_path, dpi=dpi, bbox_inches="tight")
    print(f"画像を保存: {output_path}")
    if show:
        plt.show()
    plt.close(fig)


def main() -> int:
    args = parse_args()
    try:
        path, m = select_csv(args)
        maps_dir = args.maps_dir.expanduser().resolve()
        df = read_trajectory(path)
        actual, reference, ratio = distances(df)
        participant = m.group("participant").upper()
        stamp = f"{m.group('date')}_{m.group('clock')}"
        filename = f"kazuya_recommended_A_{stamp}_{participant}.png"
        output = args.output_dir.expanduser().resolve() / filename

        print(f"分析対象: {path}")
        print(f"データ数: {len(df)} 件 / 最終時刻: {df['t'].iloc[-1]:.3f} 秒")
        print("階別サンプル数: " + ", ".join(f"{f}={int((df['floor'].astype(str)==f).sum())}" for f in FLOORS))
        print(f"実際の水平移動距離: {actual:.1f} [Unityワールド座標単位]")
        print(f"暫定推奨経路の水平距離: {reference:.1f} [Unityワールド座標単位]")
        print(f"参考迂回率（実際÷暫定推奨）: {ratio:.2f}")

        start = df.iloc[0]
        ref_start = np.asarray(RECOMMENDED["3F"][0], dtype=float)
        diff = float(np.hypot(start["pos_x"] - ref_start[0], start["pos_z"] - ref_start[1]))
        print(f"開始位置: ({start['pos_x']:.3f}, {start['pos_z']:.3f}) / 推奨経路の起点: ({ref_start[0]:.3f}, {ref_start[1]:.3f})")
        if diff > 10:
            print(f"[重要] 推奨経路の起点と実際のスタートが {diff:.1f} 離れています。迂回率は実験指標として未確定です。")
        if start["pos_y"] > 25:
            print("[注意] Body=None の場合 pos_y は頭の高さです。階別分類が妥当か画像で確認してください。")
        print("[注意] PR #13の推奨経路と炎の位置は暫定値です。条件A以外の分析には流用しないでください。")

        draw(df, maps_dir, output, participant, actual, reference, ratio, show=not args.no_show, dpi=args.dpi)
        return 0
    except (OSError, ValueError, pd.errors.ParserError) as exc:
        print(f"[エラー] {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
