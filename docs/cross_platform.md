# Linux・macOS対応とネイティブビルド

この実装は、共通の解析・グラフ編集・セッション保存・データ／図の出力を
Linux、Apple Silicon macOSで利用するためのものです。Windows版のローカルビルド経路は維持します。

## 対応範囲

| 対象 | 配布形式・ビルド環境 |
| --- | --- |
| Windows 10/11 x64 | Velopack Setup.exe。公開版の Windows 用ビルド手順を使用 |
| Linux x86_64 | tar.gz。自動テストはUbuntu 26.04、配布ビルドはUbuntu 22.04 |
| macOS Apple Silicon | DMG。PRと正式配布のCIではApple Siliconランナーを使用 |

Pythonは3.12を基本とします。Linux x86_64のQtのwheelは
glibc 2.34以降を要求します。実際の配布物にはビルド環境と収録バイナリの要件も適用されます。
Linuxの配布ビルドは古いLinuxとの互換性のためUbuntu 22.04／glibc 2.35を維持し、
テストだけを最新OSへ更新します。Macのテストとビルドは`macos-latest`のApple Siliconランナーを使い、
配布物のdeployment targetは15.0とします。
古いOSで使う場合は、そのOSに対応した依存一式を使ってネイティブに再ビルド・検証してください。
Intel Mac、Linux ARM、Alpine/musl、Windows ARMは対応対象に含めません。

**Python Procedureの実行はWindowsのみです。** Linux/macOSではRunボタンを無効にし、
実行入口も拒否します。ソースの表示・編集・変換、Command Windowの既存の制限付きコマンド、
通常の解析は利用できます。OSの隔離を外してPythonを実行する代替経路は設けません。
Linux向けnamespaces/seccomp等やmacOS向け隔離ヘルパーの実装は別の対応です。

## 配布版の使用

Linuxはtar.gzを展開し、フォルダ一式を保ったまま`./MaterialsDataStudio`を実行します。
最小構成のUbuntuでは、GUI実行に必要なライブラリを事前に導入します。

```sh
sudo apt-get install libegl1 libopengl0 libxkbcommon-x11-0 libxcb-cursor0
```

アプリランチャーと`.mdss`・`.mdsg`の関連付けを追加する場合は、展開先で次を実行します。

```sh
./MaterialsDataStudio --register-file-types
```

PreferencesのApplicationsタブからも登録できます。登録はユーザー単位で、既存の既定アプリは
変更しません。登録後はファイルマネージャーの「別のアプリで開く」でMDSを選択できます。
登録後に展開フォルダを移動した場合は、新しい場所で再登録してください。

macOSではApple Silicon用DMGから`.app`をApplicationsにコピーします。Finderからの
文書オープンは起動前・起動後の両方で受け付けます。正式配布のDMGはDeveloper ID署名・Appleの公証なしで提供します。
初回起動と更新は[macOSの導入手順](installation_ja.md#macos-apple-silicon)を参照してください。

Windowsで作成したセッションも再保存できます。元データのパスは来歴として保持し、
ZIP内のファイル名だけをOSに依存しない名前にします。

## ソースからの実行

Macでは下記の「Linux・macOS配布物の作成」の手順でSwiftUI版をビルドします。
以下はWindows・Linux向けのコマンドです。

```sh
uv sync --frozen --extra dev
uv run python -m materials_data_studio
uv run pytest
uv run ruff check .
uv run pyright
uv run pyright --project pyright-tests.json
```

MacはApple SiliconのネイティブPythonを使用します。Intel MacとRosetta上のx86_64
Pythonは対象外です。CIではApple Silicon向けwheelを利用し、Intel向けのソースビルド用
Homebrew/OpenMP準備は行いません。

Windows・LinuxではQt 6.11.2以降が必要です。Mac版の画面にはSwiftUIとAppKitを使用します。
通常のMac版ビルドとアプリ内更新ではPySide6、shiboken6、pyqtgraphを取得しません。
Macで他のOS向けのQt画面の回帰テストを行うときだけ、`--extra qt-tests`を追加します。

凍結版はフォントキャッシュを再起動後も再利用します。Macでは
`~/Library/Caches/org.kageyamalab.MaterialsDataStudio/matplotlib/system-fonts`、Linuxでは
`$XDG_CACHE_HOME/org.kageyamalab.MaterialsDataStudio/matplotlib/system-fonts`
（未設定なら`~/.cache`配下）を使用します。最初の1回はフォント走査に時間がかかる場合があります。
Graph Editorは解析を使う時点でSciPyの解析機能を読み込みます。

マーカー・線種・カラーマップの標準プレビュー224種類は、通常／Retina解像度の画像として
`resources/previews`に同梱します。標準プレビューを実行時に描き直す必要はありません。
独自の線種・パレットと、画像が利用できない場合には従来の描画経路を使用します。
生成元・Matplotlibの固定バージョン・画像のハッシュを検証し、変更があればネイティブビルド時に
再生成します。ソース変更後やwheel作成前に手動で再生成する場合は次を実行します。

```sh
uv run python scripts/render_graph_previews.py
uv run python scripts/render_graph_previews.py --check
```

wheelにはアイコン、ライセンス通知、日英の本体／Graph Viewerマニュアルと参照画像を収録します。
カレントディレクトリやソースチェックアウトに依存せず参照できます。

## Linux・macOS配布物の作成

対象OS・CPU上で実行します。Rustupに加え、macOSではXcode 26以降、LinuxではCコンパイラーを用意してください。

```sh
rustup toolchain install 1.95.0 --profile minimal
uv sync --frozen --extra dev
uv run --no-sync python scripts/build_desktop.py
```

配布版は各OS向けのRustライブラリを同梱し、XRD計算と大容量数値ファイルの処理を高速化します。
ソース版ではRustライブラリがない環境でもPython実装を利用できます。
ビルドは対応する公式ソースを SHA-256 で検証し、依存ライブラリの告知を収録します。
配布する場合は、同じ版のアプリケーションソースと対応ソースを併せて提供します。
[ライセンス・対応ソースの案内](building_and_licenses_ja.md)

ビルド先は`.test-tmp/desktop-build`、成果物は`release_assets`です。
Linuxでは凍結アプリで解析・グラフ出力・オフライン参照DB・保存のスモークテストを行います。
MacではDMGをマウントし、SwiftUIの起動設定、Qt部品が含まれないこと、同梱した処理プログラムで
解析図とグラフの両方が描画できることを確認します。

出力先は`--work`と`--output`で変更できます。
ビルド検査は`MDS_MATPLOTLIB_CACHE_DIRECTORY`で作業ディレクトリ内のキャッシュを指定し、
ユーザーの通常キャッシュを変更しません。この指定なしで検査モードだけを手動実行する場合は一時キャッシュを使います。

ローカルビルドは検査後に完成したアプリの`--prepare-runtime-cache`を実行し、その端末の
ユーザーフォントキャッシュを初回GUI起動前に準備します。結果は`user-cache-preparation.txt`に保存します。
CIではこの工程を省略し、端末固有のキャッシュを配布物へ混入させません。
`--no-prepare-user-cache`で準備を省略でき、`--prepare-user-cache`で明示実行できます。
準備できない場合も配布物は作成し、アプリ側で必要時にキャッシュを作成します。
ダウンロードしたアプリでも、GUIを開かずにその端末のキャッシュを準備できます。

```sh
"/Applications/Materials Data Studio.app/Contents/MacOS/MaterialsDataStudio" --prepare-runtime-cache /tmp/mds-cache-preparation.txt
```

MPのデータ・検索索引は必要になる検索時に扱う方針を維持し、ビルドや登録に一括生成を追加しません。

同じバージョンを再ビルドした場合は、古いDMGを取り出してから新しいDMGを開き、
新しい`.app`をApplicationsへコピーしてください。マウント中の古いDMG内のアプリは更新されません。

macOSで署名する場合は、Developer ID証明書をキーチェーンに用意してから設定します。

```sh
export MDS_MAC_SIGN_IDENTITY='Developer ID Application: Your Organization (TEAMID)'
export MACOSX_DEPLOYMENT_TARGET=15.0
uv run --no-sync python scripts/build_desktop.py --notary-profile your-notarytool-profile
```

`--notary-profile`は事前に`xcrun notarytool store-credentials`で作成したプロファイルです。
アプリの検証、公証・チケットの添付、DMGの作成・署名・公証を経てからチェックサムを作成します。
署名を設定せずにビルドした場合は、開発用の署名状態のままになります。

## CI と配布ビルド

プルリクエストではWindowsのPython 3.12・3.14とLinuxで変更範囲に応じたテストを実行します。Apple Silicon macOSでは起動・描画を確認します。共通基盤などの変更時や定期実行では全件テストを行います。
3 OSともRustライブラリをビルドして検証します。各OSの全件テストは `ci-native.yml` の手動実行でも選択できます。通常のmainマージ後は軽量な公開用検査を行います。

```sh
gh workflow run ci-native.yml --ref main -f platform=macos
gh workflow run desktop-packages.yml --ref main -f platform=macos
```

`desktop-packages.yml` は選択した対象をネイティブにビルドし、チェックサムとともに
Actions の成果物に保存します。Linux のビルドは ABI 互換性のため Ubuntu 22.04 を使います。
正式配布では [Desktop release](maintainers/releases.md) を選び、パッケージを対応ソースとともに
リリースページへ掲載します。配布の承認は [公開用ルール](maintainers/publication_policy.md) に従います。

正式配布のCIではApple Silicon用DMGを作成し、マウントしたアプリの構成と動作を検証します。
DMG内のファイルはローカル審査用の非公開CI成果物に含めます。

## 検証上の区別

Linux上のテストやMac向け分岐の単体テストは、macOS実機での検証の代わりにはなりません。
macOS版の配布ではApple Silicon上のDMG検証とローカル監査の成功を確認します。
Igor Proの実機転送は別途確認が必要です。macOSの`.app`起動とファイル関連付けに対応し、
Linuxでは互換ランチャーの明示設定かH5XPへの書き出しを利用します。

## Apple Silicon向けSwiftUI版

通常のビルドでSwiftUI版が起動します。確認用のDMGの名前に`swiftui`を付ける場合は
`--swiftui`を指定してください。

起動画面の**ワークスペースを開く**から解析またはグラフエディターを選びます。文書は**最近使った文書**の
一覧から選ぶか、**文書を開く**から探せます。作業画面では左で
対象を選び、中央で図や表を確認し、右のインスペクタで設定します。左の検索欄で一覧を絞り込めます。
ペインの境界をドラッグすると幅を変更できます。サイドバーとインスペクタはツールバーまたは
「表示」メニューから開閉できます。

解析グラフの左ドラッグで移動、右ドラッグで範囲拡大、ホイールやピンチで拡大・縮小できます。
右クリックして **軸範囲** で数値を入力するか、**全体を表示** で元に戻します。
**データセットのスタイル** で選択中のデータの線種、マーカー、凡例の文字列を変更できます。
主グラフと同じ横軸の残差は、主グラフの下に連動して表示されます。
XRDのピークフィッティング中は **フィットログ** で各サイクルのRwpと変化量を確認できます。

Materials AnalysisでXRD・MPMS・PPMSデータを取り込み、ツールバーからMDSSに保存、
図の書き出し、表示中のプロットのGraph Editorへの転送を行えます。Graph Editorでは
インスペクタで軸ラベル・範囲・トレースの外観・Quick Fitを操作し、波形や表を選んでセルを編集できます。
**Graph Commands**では共通コマンドエンジンを使えます。保存したMDSGは既存のデスクトップアプリで開けます。
XRDの**相検索・照合**では実験データセット、放射線、検出条件を選び、ピークを検出します。
対象ピークを選んでから検索条件と参照データベースを指定し、結果を回折プロットで確認します。
選んだ参照パターンやマーカーはXRDに追加できます。**ピークフィッティング**では
実験データとCIF相を選び、arPLSバックグラウンドを適用してから、範囲と精密化する
パラメータを指定します。観測値・計算値・残差を確認し、図や結果表を書き出せます。
相検索の**データベース**でCOD InorganicとMaterials Projectのインデックスを登録・検証できます。
CIFを取り込むとき、またはシミュレーション済みの相で**CIF構造を編集**を選ぶと、単位格子、
原子サイトとシミュレーション条件を編集できます。編集した構造は別のCIFに保存できます。

MPMSでは試料情報と単位を設定し、Curie–Weissフィットを実行できます。PPMSのインスペクタでは
低温比熱、Debye–Einstein、残差エントロピー、輸送フィットを設定できます。カスタムプロットでは
計算列を作成し、軸を選び、式を当てはめます。残差が得られたらインスペクタでデータと切り替えられます。
**その他**からモル質量計算、Shannon半径、RASX変換を開けます。RASX変換では複数のファイルを選んでXYまたはDATで書き出せます。
同じメニューの**解析ワークベンチ**では、データセットを選んで結果表を比較・書き出し、解析レシピのプレビューと一括適用、試料情報の登録、処理履歴の確認ができます。
**復元センター**では、このアプリが保存したセッションやグラフの復元ファイルを未保存のコピーとして開けます。
**Materials Data Studio → 設定**（⌘,）で、外観、操作部品の密度、起動時のワークスペース、
Igor Proの場所を設定できます。図の設定は解析プレビューのラベル、目盛り、文字、色に反映されます。
**解析プロットを書き出す**では同じ外観が使われ、形式に応じて寸法、解像度、対象の曲線を指定できます。
**前回のワークスペースを復元**を選ぶと、
起動時に前回開いていた保存済み文書を開きます。自動保存した作業は復元センターで開けます。
Graph Editorで**グラフ文書に追加 → ウェーブを読み込む**を選ぶと、テキストをプレビューして
ウェーブ名と数値・テキストの形式を指定できます。ITXはそのまま読み込めます。
インスペクタの**グラフを編集**では、トレース・画像・注釈の追加、凡例の表示切り替え、
データに合わせた軸範囲の調整ができます。
**グラフを書き出す**で元の図のサイズを維持するか、寸法を指定して画像を保存できます。
選んだトレースや画像のデータはCSVやTSVに書き出せます。
**Igor Proへ送る**では編集できる実験ファイルを作成して開きます。

SwiftUI版は既存のPythonの解析処理・文書の読み書き・図の書き出しを使用します。
Apple SiliconのmacOS 15以降を対象とし、macOS 26以降ではズーム操作に
Liquid Glassを使用します。

### Macでのデータ比較とXRD逐次解析

材料解析のXRD・MPMS・PPMS切替の隣にあるメニューで、現在の測定画面のデータセットを
一括表示・非表示にしたり、配色を変更したりできます。項目をControlキーを押しながら
クリックすると上下に移動できます。グラフエディタではインスペクタでトレースの色と
不透明度を選び、**適用**を押します。

1. XRDの実測パターンとCIFを読み込み、ツールバーの**逐次Le Bail解析**を開きます。
2. 相、X線源、プリセットを選び、処理する順にパターンを有効にします。
   測定条件を入力し、Returnで確定します。基準を中心に解析する場合は行のメニューから
   **基準に設定**を選びます。
3. 2θの上下限を入力するか**測定範囲を使用**を選び、**実行**を押します。
   一時停止は現在のパターンの計算後に反映されます。Rwpと警告を確認し、
   **フィットを表示**で観測値・計算値・残差を比較します。
4. **CSVを書き出す…**で結果一覧を保存できます。**グラフエディタ…**から指標の推移や
   回折マップを編集できます。反射指数は `1 1 0; 2 0 0` のように入力します。
   **測定順**をオフにすると縦軸に測定条件を使います。
5. **完了**で閉じ、解析セッションを保存すると、シーケンスと結果が残ります。

#### 逐次解析の設定とフィットの確認

**逐次Le Bail解析**の**シーケンスの操作 → 解析戦略を編集**で、初期値、パラメーターの
上下限、バックグラウンド、解析ステージの順序、品質判定のしきい値を設定します。
実行前に**事前チェック**を押すと対象パターンとCIFを確認できます。
各行のメニューで分岐と区間を指定し、**シーケンスの操作 → 相の区間設定**で区間ごとの
CIFと解析戦略を選びます。パターン別設定が優先され、**個別設定を解除**で区間設定に戻ります。

**ピークフィッティング**の**逐次解析のテンプレートに使用**で現在値かフィット結果を選べます。
1件だけ再調整する場合は行のメニューで**ピークフィッティングで開く**を選び、
**逐次解析に適用**で結果を戻します。**完了**で適用せずに戻ります。
フィットログを確認して採用した結果はCIFとして書き出せます。
**詳細フィットを書き出す**では指定フォルダにフィットデータと関連ファイルを保存します。

**シャノン半径**の周期表では、原子半径・共有結合半径・ポーリングの電気陰性度で
色分けできます。灰色は値がない元素です。元素を選ぶと配位数・酸化数別のイオン半径を確認できます。

### Macで複数ファイルを追加する

解析画面では取り込み先のモジュールを選び、ツールバーの「＋」から複数のデータファイルを
選択します。グラフエディタでは「＋」の波形読み込みを使います。どちらの画面でも
Finderからファイルをまとめてウインドウにドロップできます。
列の指定やCIFの確認はファイルごとに行います。キャンセルするとそのファイルを飛ばして
次に進みます。読み込めなかったファイルは最後にまとめて表示します。

### グラフの書式とアプリのバージョン

グラフを選び、右サイドバーの「詳細な書式設定」で編集対象を選択します。
軸・トレース・注釈と凡例・画像・カラースケール・図のサイズの設定を検索し、
項目を開いて変更してから「適用」を押します。「ほかの軸にも適用」では変更した項目だけを
選択した軸に反映できます。1回の適用をまとめて取り消せます。

設定の「ソフトウェアアップデート」でダウンロード元を選び、確認後に変更先のバージョンを指定します。
旧版へ戻す前に文書をバックアップしてください。SwiftUI版の自動インストールに対応しない
リリースでは、検証済みのDMGを空きのあるフォルダへ保存し、Finderで開いてください。
