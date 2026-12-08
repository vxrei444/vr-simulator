# WebGL版 作業ログ（Claude）
このクローン（vr-simulator-webgl）だけで作業。git の commit / push / pull は一切しない。

## 16:25 スマホ操作用スクリプトを追加
- Assets/sho/WebGL/Sho_MobileControls.cs … スマホで開いたときだけ自動で出る簡易コントローラー
  （左: スティックで移動 / 右半分ドラッグ: 見回す / RUN: 押している間走る / CROUCH: しゃがむ切替）
- Assets/sho/WebGL/Editor/Sho_WebGLBuilder.cs … メニュー Tools > WebGL > Build for Smartphone
  （シーン: StartScene, 実験場A/B/C, ResultScene → 出力先 WebGLBuild/）
- Unity Hub で Web モジュールが入っていることを確認済み

## 16:29 Unity でプロジェクトを開いた → コンソールのエラーなし

## 16:30 1回目のビルド → 失敗（約2分）
- 原因（Editor.log より）: Meta の音声SDK（com.meta.xr.sdk.voice 85.0.1）の中の
  WebSocket.cs 731〜732行目に、WebGL のときだけ使われるコードの書き間違いがある
  （error CS1501 / CS0103）。自分たちのコードの問題ではない。
- 対処方針: このパッケージを Packages/ にコピー（＝このプロジェクト専用版にする）して、
  その2行だけ直す。GitHub には上げない。

## 16:37 パッケージのコピー中に中断（219/2111 ファイルまで）
- 途中までのコピーが Packages/com.meta.xr.sdk.voice に残っている → 続きをコピーして完成させる

## 16:45 方針変更（コピーが遅すぎたため）
- PC の共有フォルダ経由だと 2100 ファイルのコピーに数十分かかるので中止。
- 途中までのコピーは Unity が読まない場所（プロジェクト直下の `_voice_copy_unused/`）へ移動。
  → あとで消してOK（このフォルダは使っていない）。
- 代わりに Library/PackageCache の中の WebSocket.cs を直接2行修正（元ファイルは `_WebSocket.cs.orig` に保存）。
  ※ Library はGitHubに上がらない場所。Unity がパッケージを入れ直すと元に戻ることがあるので、
    その時はまた同じ修正が必要。
- これから2回目のビルド。

## 16:47 画面操作が停止された（ユーザーの緊急停止）
- 2回目のビルドはまだ実行していない。修正は済んでいるので、Tools > WebGL > Build for Smartphone を押せば再ビルドできる状態。

## 16:53 画面操作の許可をもらって2回目のビルド開始
- Unity 下部に「immutable packages were unexpectedly altered」の黄色い警告 → さっき修正したパッケージのことなので想定どおり（無視してOK）

## 16:55 2回目のビルド → また失敗（約1分）
- 同じ Meta 音声SDK の、別のファイル（WitRequest.cs, VoiceLipSyncMic.cs）でも WebGL 用コードが壊れていた。
  → 1か所ずつ直すのはキリがないと判断。
- 対処: 音声SDK はこのプロジェクトでは使っていない（Assets 内に参照なし）ので、WebGL版クローンからだけ外す。
  Packages/manifest.json の "com.meta.xr.sdk.all"（全部入り）を、中身のうち音声SDK以外の7個に置き換え：
  core / audio / haptics / mrutilitykit / platform / interaction / interaction.ovr
  元の manifest.json は `_manifest.json.orig` に保存。
- Unity がパッケージを読み直すのを待ってから3回目のビルド。

## 16:58 音声SDKが外れたのを確認 → 3回目のビルド開始
- 16:59 Unity がプラットフォームを Web に切り替えて、全テクスチャ等を Web 用に読み込み直し中（初回だけ時間がかかる）
- 17:08 読み込み直しが終わって、ビルド本体（シェーダーのコンパイル）に入った
- 17:20 シェーダーのコンパイル中（Lit などの種類が多く時間がかかる）
- 17:27 シェーダー完了 → C# を C++ に変換して WebAssembly にコンパイル中（ビルドの最後の大きな工程）
- 17:33 C++→WebAssembly のコンパイル 100/736（あと20〜30分ほどの見込み）
- 17:42 コンパイル 357/736。ユーザーが外出するのでここで一区切り。

## ★ 再開のしかた（ここを見ればOK）
- ビルドは PC の中だけで動いていて Wi-Fi は不要。PC をつけっぱなし（スリープさせない）なら、このまま最後まで終わる。
  終わると Unity に結果のダイアログが出て、プロジェクト直下に `WebGLBuild/` と `WebGLBuild_result.txt` ができる。
- 途中で PC を閉じた・Unity を閉じた場合も大丈夫。コンパイル済みの部分は Library/Bee に残っているので、
  Unity でこのプロジェクトを開いて **Tools > WebGL > Build for Smartphone** を押せば続きから速く進む。
- できたあと: プロジェクト直下の **`スマホで開く.bat`** をダブルクリック →
  黒い画面に出る `http://192.168.x.x:8080` を、PC と同じ Wi-Fi につないだスマホのブラウザで開く。
  （初回にファイアウォールの確認が出たら「プライベート ネットワーク」で許可）

## これまでに変えたもの（すべてこのクローンだけ。git には何もしていない）
- 追加: Assets/sho/WebGL/Sho_MobileControls.cs, Assets/sho/WebGL/Editor/Sho_WebGLBuilder.cs,
        スマホで開く.bat, serve_webgl.ps1, WebGL作業ログ.md
- 変更: Packages/manifest.json（音声SDKを外した。元は _manifest.json.orig）
        ProjectSettings（ビルド先を Web に切替・WebGL の圧縮なし等、ビルドメニューが自動で設定）
- 消してOK: _voice_copy_unused/, _WebSocket.cs.orig, WebGLBuild_result_1回目.txt, WebGLBuild_result_2回目.txt

## 12/4 13:17 再開
- 前回のビルドは 388/736 の所で中断していた（PC のスリープ等で Unity が終了）。Unity も閉じていた。
- Unity Hub からプロジェクトを開き直して、ビルドを続きから実行する。
- 13:25 Unity は開けた（コンパイル成功）。ただ PC の画面がロックされて操作できなくなったので、ロック解除待ち。
- 13:30 ビルドメニューに「依頼ファイル（WebGLBuild_request.txt）を置くと自動でビルド開始」する仕組みを追加。
  依頼ファイルも置いたので、Unity がスクリプトを読み直した時点でビルドが自動で始まる。
- 13:35 PC が自動でスクリプトを読み直して、依頼ファイルどおりビルドが自動で始まった（画面操作なし）
- 13:42 シェーダーは前回の分が使えて一瞬で終了。WebAssembly コンパイル 115/736
- 13:56 コンパイル 713/736 → 最後のリンク（1つのファイルにまとめる工程、数分〜十数分）

## 14:07 ★ビルド成功（200MB、約36分）→ WebGLBuild/ にできた

## 14:15 動作テスト（クラウド側のブラウザでスマホ表示を再現して起動）→ 起動直後に停止
- ログ: 「mr utility kit shared library is not supported on this platform: 'WebGLPlayer'」の直後に
  「RuntimeError: null function」でゲームが止まる（ロード画面のまま）。
- 原因: Meta の MR Utility Kit など、Quest 本体専用の部品が WebGL で動こうとして落ちている。
- 対処: このプロジェクトのコードで使っていない Quest 専用パッケージ4つを manifest から外す
  （mrutilitykit / sdk.audio / sdk.haptics / sdk.platform）。残すのは core / interaction / interaction.ovr。
- 再ビルド（4回目）。2回目以降なので前より速いはず。
- 14:18 Unity にパッケージを読み直させた（Ctrl+R）→ 4つ外れたのを確認、コンパイルエラーなし。4回目のビルド開始

## 14:50 4回目のビルド成功（178MB）→ 起動テスト：ゲームは動いた！ ただしスマホ用ボタンが出ない
- StartScene が表示されることを確認（Participant ID の表示、A/B/C の箱が見える）。クラッシュなし。
- ボタンが出ない原因: 最終版のシーンでは Quest 用の「OVRCameraRig Variant」で動いていて、
  PC 用の Player（Sho_PlayerMovements 付き）は非表示（オフ）になっていた。
  スマホ用コントローラーは Sho_PlayerMovements を探していたので、見つからず何もしていなかった。
  （Quest 用カメラはブラウザでは頭の高さも取れないので、視点が床近くになっていた）
- 対処: Sho_MobileControls.cs を修正。ブラウザで動くときは
  Quest 用カメラ（OVRCameraRig）を止めて、PC 用の Player をオンにする。
  スマホ → タッチ操作のボタンを出す / PC のブラウザ → いつものキーボード＋マウス。
- 5回目のビルド（スクリプト1つの変更なので前より速いはず）
- 15:08 5回目のビルドを依頼したが、PC の画面がロックされていて Unity が止まっている（ロック中はビルドが進まないことが分かった）。ロック解除待ち。
- 15:14 ロックが解除されて Unity が動き出し、5回目のビルドが進行中
- 15:23 依頼ファイル方式はスクリプト読み直しで取り消されていたので、メニューから手動でビルド開始

## 15:36 ★5回目のビルド成功（176MB）→ スマホ表示で動作確認 OK
- StartScene でスマホ用ボタン（左下スティック / RUN / CROUCH）が表示された
- スティックで前に歩く → 箱に入って実験場（教室・煙あり）に移動できた。移動後もボタンが出る
- 画面右側のドラッグで向きが変わることも確認
- 未確認: 実際のスマホでの重さ（初回ダウンロード約120MB）、ResultScene まで通しでのプレイ、スマホで開く.bat の動作

## 遊び方
1. プロジェクト直下の「スマホで開く.bat」をダブルクリック
2. 黒い画面に出る http://192.168.x.x:8080 を、PC と同じ Wi-Fi のスマホで開く
   （初回はファイアウォールの確認 →「プライベート ネットワーク」で許可）

## 12/7 炎がピンクの四角になる件
- 原因: 炎のプレハブ Assets/yuan/使用した素材/LargeFlames.prefab が参照しているマテリアル2つが
  リポジトリに入っていない（どのクローンにも無い）。マテリアル無し＝ピンク表示。
  → Unity エディタで開いても同じはず。正攻法は yuan さんにマテリアル（.mat と .meta）を上げてもらうこと。
- WebGL版の応急処置: Assets/sho/WebGL/Sho_WebGLFireFix.cs を追加（yuan さんのフォルダは触らない）。
  実行時に、マテリアルが無いパーティクルへ炎（オレンジ・加算）／煙（灰色・半透明）のマテリアルを付ける。
- 6回目のビルドへ
- 12/7 12:00 発表で QR から遊べるようにしたい → ネットに公開する方針に変更
  - ビルド設定を変更: 圧縮なし → Gzip 圧縮＋どのサーバーでも開ける設定（約120MB → 約1/3 の見込み）
  - 6回目のビルドは、ユーザーが Unity でメニューを押して実行する（PC を使用中のため）
- 12/7 Netlify に公開: https://gleaming-entremet-21e49d.netlify.app
  - QR コード画像を作成: QR_避難シミュレーター.png（読み取りテスト OK）
  - 注意: 今アップされているのは前の版（炎ピンク・圧縮なし）。Tools > WebGL > Build for Smartphone で作り直してから、
    Netlify の同じサイトの「Deploys」に WebGLBuild フォルダをドラッグし直すと、URL と QR はそのままで中身が新しくなる
  - 確認時、サイトは 401（Netlify のログイン画面へ移動）だった → サイトの「受け取り（Claim）」か、公開設定の確認が必要

## 12/8 炎の見た目と火の粉
- Sho_WebGLFireFix.cs を更新（WebGL版のみ・yuan さんのフォルダは触らない）
  - 炎：下がふくらんだしずく形の画像＋色を「白っぽい黄 → オレンジ → 赤 → 透明」と変化、上ほど細く
  - 火の粉：白っぽい黄 → オレンジ → 赤で消える。建物に当たったら消える設定＋寿命を 0.8〜1.6 秒に短縮
    （元の FireEmbers は当たり判定なし・寿命2〜3秒で、床や天井を突き抜けて3階まで上がっていた）
- 反映には再ビルドが必要
