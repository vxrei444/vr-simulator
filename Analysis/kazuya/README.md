# VR避難ログ分析ツール（kazuya）

## 概要

Unity・Meta Quest 3で記録したVR火災避難訓練の軌跡CSVをPythonで分析するツールです。

PR #13で追加された既存の分析コードを参考に、入力・出力パスの指定、P00の除外、条件別の集計などを改善しています。

## ファイルの説明

- `kazuya_step7_recommended_review.py`：条件Aの実測軌跡と暫定推奨経路を見取り図上に可視化
- `kazuya_step8_all_review.py`：A・B・Cなど複数条件の軌跡CSVをまとめて集計

## 実行環境

Python 3と、NumPy・Pandas・Matplotlibを使用します。

```powershell
py -m pip install numpy pandas matplotlib
```

以下のコマンドはリポジトリのルートディレクトリから実行してください。

## Step8：避難軌跡の一括集計

レビュー用（テスト参加者P00を含む）：

```powershell
py ".\Analysis\kazuya\kazuya_step8_all_review.py" `
    --mode review `
    --input-dir "$HOME\Desktop\VR_PR14_LogTest\EvacLogs" `
    --output-dir "$HOME\Desktop\VR_PR14_LogTest\Results\python_pr"
```

本番データ用（P00を除外）：

```powershell
py ".\Analysis\kazuya\kazuya_step8_all_review.py" `
    --mode production `
    --input-dir "$HOME\Desktop\VR_PR14_LogTest\EvacLogs" `
    --output-dir "$HOME\Desktop\VR_PR14_LogTest\Results\production"
```

出力ファイル：

- `kazuya_all_results.csv`：試行別の分析結果
- `kazuya_condition_summary.csv`：条件別の集計結果

## Step7：条件Aの軌跡可視化

```powershell
py ".\Analysis\kazuya\kazuya_step7_recommended_review.py" `
    --input-dir "$HOME\Desktop\VR_PR14_LogTest\EvacLogs" `
    --maps-dir ".\Analysis\taiki\practice\maps_A" `
    --output-dir "$HOME\Desktop\VR_PR14_LogTest\Results\figures" `
    --participant P00 `
    --no-show
```

既存の `Analysis/taiki/practice/maps_A/` にある1F・2F・3Fの見取り図を利用します。

## 分析結果の注意点

- 水平移動距離はUnityのX・Z座標を用いて計算します。上下移動は直接含まれません。
- Unity座標の1単位が現実の1mに一致するかは別途確認が必要です。
- 推奨経路はPR #13由来の暫定値です。
- 迂回率は参考値であり、研究で正式に使用する前に経路の検証が必要です。
- P00は動作確認用IDです。実験本番では参加者ごとのIDを使用してください。
- 条件B・Cの見取り図上の軌跡可視化は今後の課題です。

## 動作確認

2026年11月29日にQuest 3で取得したP00の軌跡CSVを使用しました。

| 条件 | 避難時間（秒） | 水平移動距離（Unity単位） |
|---|---:|---:|
| A | 99.8 | 567.0 |
| B | 51.5 | 318.1 |
| C | 110.8 | 630.2 |

Step8について、reviewモードで3件を集計し、productionモードではP00の3件をすべて除外できることを確認しています。

## データの管理

実験参加者の個別ログや分析結果は原則としてGitHubへ追加せず、適切な別フォルダで管理してください。

## 今後の改善

- 正式な推奨避難経路の作成
- 階段・上下移動を考慮した分析
- 条件B・Cの軌跡可視化
- 視線ログ・煙曝露ログとの統合分析
- 複数参加者の統計解析