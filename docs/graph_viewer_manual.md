# Graph Editor マニュアル

[English](graph_viewer_manual_en.md) | [日本語](graph_viewer_manual.md) · [Documentation / 文書一覧](index.md)

**対象:** v0.18.7

Windows・Linux版では、Command Windowの文字または矢印をクリックすると、コマンド入力欄を開閉できます。

**更新日:** 2026-12-23

データの準備からグラフ作成、解析、仕上げ、出力まで、目的別に使い方をまとめています。画面例は合成データです。

ドロップダウンと数値入力欄はホイールで変更されません。周囲のパネルをスクロールできます。
値の変更にはクリック・キーボード・入力欄の上下ボタンを使います。グラフ上の拡大・縮小操作はそのままです。

左右の欄は、右上の **Workspace** の下にあるアイコンで開閉できます。プロパティは見出しの山形アイコンで展開し、色は選択色を背景にしたコードで確認できます。色の設定欄を押すと、**標準**タブで色見本から選ぶか、**ユーザー設定**タブで連続パレット・明度・RGB/HSL・カラーコードを調整できます。どちらのタブでも現在の色と新しい色を見比べながら不透明度を変更できます。新規の色は不透明度100%です。

## 目次

- [1. はじめに・画面と基本操作](#section-1)
- [2. データの読み込みとwaveの整理](#section-2)
- [3. tableで値を確認・編集する](#section-3)
- [4. wave演算と信号処理](#section-4)
- [5. グラフ・trace・軸を作る](#section-5)
- [6. 線・marker・軸・文字の書式](#section-6)
- [7. 注記・凡例・描画とマウス操作](#section-7)
- [8. 画像・ColorScale・ROI](#section-8)
- [9. 分布図・Contour](#section-9)
- [10. fitと仮説検定](#section-10)
- [11. 複数図・inset・Layout](#section-11)
- [12. 保存・出力・Igorへ送る・共有](#section-12)
- [13. CommandとPythonによる自動化](#section-13)
- [14. Igor / IPFの変換と困ったとき](#section-14)

## 1. はじめに・画面と基本操作

**用紙全体を表示（Fit page）** は四隅の枠に用紙を描いたボタンです。拡大した図の全体を確認するときに使います。右の **Properties** では項目名の前のアイコンが設定の種類を示します。山形を押すと展開・折りたたみができます。

右側のPropertiesでは、矢印と太字の見出しのどちらを押しても設定欄を開閉できます。キーボードではTabで見出しに移動し、スペースで開閉します。Quick Fitで三角の実行ボタンを押すと、計算中は四角の停止ボタンに変わります。


中央の作業面には図の用紙が表示されます。**用紙全体を表示** でウインドウに合わせて表示できます。
表示倍率は画面上の見え方を変え、図そのものの寸法は **Geometry → Size** で設定します。

左欄の検索でWave、グラフ、フォルダーを絞り込めます。検索をクリアすると元の展開状態に戻ります。
Experimentツリーでグラフを展開するか、用紙上の軸やトレースを選ぶと、その設定へ移動できます。
右欄の最上部に図と対象の名前が表示され、各セクションは個別に折りたためます。
**現在の対象の設定を検索…** に日本語または英語で入力して結果を選ぶと、セクションが開き、入力欄に移動します。

![設定項目検索で主目盛の長さを見つけた例](screenshots/102_graph_property_search.png)

### Graph Editorを開く・プロットを受け取る

ウェルカム画面、材料解析の右上にある **ワークスペース**、または保存済みの
`.mdsg` からGraph Editorを開きます。材料解析を閉じてもGraph Editorは開いたままです。

材料解析で **Send to Graph Editor** を選ぶと、表示中の図を転送できます。
グラフ文書が開いているときは、新規文書、グラフとWaveを追加、トレースを追加、
Waveのみ追加から選べます。トレース追加時は転送先のグラフの軸を使います。
既存文書への追加はUndoで一度に取り消せます。転送済みデータは元のセッションを閉じても残ります。


Graph Editorは、wave（数値・文字データ）、グラフ、tableをまとめて編集する独立ウィンドウです。
メイン画面の **Tools > Graph Editor / Igor Import**、またはEditorの **File > Open experiment / graph…** から開きます。
`.pxp`、`.h5xp`、`.mdsg`をメイン画面やEditorへドロップすることもできます。

メイン画面の **Send to Graph Editor** では、表示中のXRD反射指数ラベルも引き継ぎます。
**Text / Legend** で文字と書式を編集できます。MDSGへの保存やH5XPへの出力・送信でも、
フォント・色・角度を持つ、traceに付いたテキストとして保持します。

![合成データだけを用いたIgor PXP Viewerの2D画像表示](screenshots/34_pxp_viewer.png)

左のツリーでwave・graph・table・procedureを選び、中央で内容を確認します。
グラフの対象を選ぶと右側に **Properties** が表示されます。区切りをドラッグして各領域の幅を調整できます。
上のツールバーでは、**Save graph document** の右に **Undo／Redo**、**Fit page** の右に **Send to Igor Pro** があります。

![合成データによるGraph EditorのProperties操作](screenshots/37_graph_editor.png)

**Axes > Ticks and Grids** で指数表記の切り替え範囲と表示方式、指数スケーリングを設定できます。Gridでは主目盛だけ、または主目盛と副目盛の両方に線を表示し、色・太さ・描画区間を調整できます。**Label Options > Labels** の **Axis Only** は軸ラベルだけを残し、**Off** は両方のラベルを隠します。

![軸ラベルだけを表示したグラフとLabel Options](screenshots/98_graph_axis_label_options.png)

### データフォルダーの管理

左の **Data Folders** で `root` またはフォルダーを右クリックして、新規作成、名前変更、削除、作業フォルダーへの設定ができます。使用中のWaveがある場合は、Waveを別のフォルダーに移すか削除してからフォルダーを削除します。Waveを右クリックして **Wave Information** を開くと、型・次元・単位・スケール・ノートを確認できます。

![左ペインでデータフォルダーを表示](screenshots/99_graph_data_folders.png)

元のPXPは変更しません。再編集には **MDSG**、Igorへ渡す場合には **H5XP**、完成した図には **Export Figure** を使います。
保存した文書は **File > Open Graph Document (.mdsg / .h5xp)** から再び開けます。
保存した編集の読み込み、ウインドウのリサイズ、カラム境界の移動に合わせて、グラフを
描画領域へ自動的に合わせます。文字・マーカー・注記も表示倍率に追随します。
図の出力寸法はPropertiesで設定します。
メイン画面のSave Sessionは独立したGraph Editorを保存しません。
編集はこのEditor内のUndo/Redo（Ctrl+Z/Ctrl+Y）で戻せます。`[Modified]` は未保存の編集を表します。

**Help > Graph Editor Manual (English)**（F1）または日本語版からこのガイドを開けます。
自動化の説明は **Help > Python / mds Help…** にあります。ヘルプを開いたまま作業できます。

![合成データを用いたGraph EditorのHelpメニュー](screenshots/77_graph_help_menu.png)

**ヘルプの左隣の「表示（View）」メニュー** に、データセット欄・設定欄の切替、
グラフを広く表示、配置を初期化、パネルを再表示をまとめています。上部の表示切替ボタン列は廃止しました。
**グラフを広く表示** は左右の欄とCommand／Procedureを隠し、wave・履歴・Procedure本文を保持します。
**パネルを再表示** で直前のドック配置へ戻り、表示メニュー内の **コマンドウインドウ**・
**プロシージャウインドウ** のチェックで個別に表示・非表示にできます。別ウインドウ化・ドックへ戻す操作も
同じメニューにあります。エディタを閉じたときのドックの位置・大きさ・表示状態を記憶します。
カラム境界のダブルクリックでも幅を初期値へ戻せます。

### ソフト内での更新

Macでは「設定 → 一般 → ソフトウェアアップデート」で更新元を選べます。`tanabe0719` では現在より新しい公式の最新安定版を案内します。`pawawa-pururun` では開発版や旧版も選べます。更新前に作業を保存してください。旧版では新しいファイルを開けない場合があります。

Windowsのインストーラ導入版では、起動時に更新を確認し、新しい版があればリリースノートと選択肢を表示します。**更新をダウンロード** の後、**再起動して更新** を選びます。適用前に未保存のセッション・グラフを確認し、**後で** を選べば現在の版を使い続けられます。**今後は起動時にアップデートを確認しない** で自動確認を止め、**Help → 起動時にアップデートを確認** で再度有効にできます。メイン画面・Graph Editorの **Help → アップデートを確認…** は無効化後も利用できます。ダウンロードと適用には確認が必要で、起動時に黙って更新を適用しません。

0.15.0より前の版にはこの機能がないため、最初の導入には最新版のSetupを使用してください。ソース版・portable版もSetupで導入します。設定・保存ファイル・参照DBは保持され、更新確認で測定データを送信しません。

## 2. データの読み込みとwaveの整理

### テキストを読み込む

**Data > Load General Text…**（Ctrl+I）またはDAT/CSV/TSV/TXT/XYのドロップで読み込みます。
プレビューで区切り、先頭データ行（1始まり）、直前行を列名にするかを確認します。
各列にNumber / Text / Skipとwave名を指定します。Number列の空欄や数値化できない文字列はNaNになり、行の並びは維持されます。
既存waveの置き換えにはOverwriteと確認が必要です。Stopで読み込みを中止できます。

![ヘッダ除去と列ごとのwave読み込み](screenshots/42_graph_wave_import.png)

Quantum Design DATは `[Data]` の後の列名とデータを読み込みます。
空のComment列や欠損値を含む場合も列位置を確認してください。

![合成Quantum Design DATのData区切り・列名・空欄の読み取り](screenshots/60_quantum_design_import.png)

### Igor Text Waveの読み込みと保存

**File > Load Igor Text Waves…** または `.itx` ファイルのドロップでWaveを読み込めます。
2次元Waveを **Graph > New Graph… > Image plot** で選ぶとヒートマップを表示できます。
保存は **Save Wave…** でIgor Text Wave形式を選びます。座標のスケール、単位、次元ラベルも一緒に保存できます。

### 作成・編集・名前と単位

**Data > Make / Duplicate / Rename / Delete** でwaveを整理します。
**Edit Wave…** またはツリーの右クリックでセルを編集し、**Apply to Working Wave** で確定します。
Ctrl+C/Ctrl+Vで矩形範囲をコピー・貼り付けできます。編集時の値は表示桁数より高い精度を保持します。
3D/4Dデータはlayer/chunkを選択して編集します。

![全精度の編集用waveテーブル](screenshots/43_graph_wave_edit.png)

**Scaling** で座標の開始値・間隔・単位、**Redimension** でサイズを変更します。
X/Yや誤差waveの長さが合わなくなる変更は拒否されます。削除前に依存するグラフ等を確認してください。
traceを削除するだけならwaveは残ります。

**SetDimLabel…** は次元と各位置のラベル、**Note…** は注記を編集します。
ラベルindex -1は次元全体の名前、空欄はラベルの消去です。注記は置換または追記できます。
Data Folderの名前変更・移動とwaveの移動では、関連するグラフ・tableの参照も更新されます。

## 3. tableで値を確認・編集する

ツリーのTablesからtableを選びます。**Table > New Table…** ではwaveを選び、ドラッグで列順を変えます。
**Modify Columns…** で名前と列を変更します。長さが異なる列の末尾は空欄です。
セルのダブルクリックまたは **Edit cells…** でwaveを編集し、Applyで確定、Cancelで取り消します。
tableの削除はwaveを削除しません。waveの変更は関連グラフにも反映されます。

![合成データによる複数waveのtable](screenshots/52_graph_table.png)

![合成データによるtable内waveの編集画面](screenshots/53_graph_table_edit.png)

**Data > Table Format…** で表示桁数、数値形式、幅、単位見出しを指定します。
表示桁数を変えても元の値は丸めません。Commandではフォント・色・配置・列見出しも設定できます。
データ列に加え、scaled index列（`.i`）とdimension label列（`.l`）を表示できます。これらの派生列は読み取り専用です。

## 4. wave演算と信号処理

### 演算して派生waveを作る

**Data > Calculate Wave…** で `signal - reference` などを入力します。一覧の `w1`、`w2` などをコピーして使えます。
座標・単位の一致を確認し、必要な場合だけpoint-index演算または先頭waveへの1D補間を選びます。
補間範囲外はNaNです。結果の物理単位は確認してください。入力waveは残ります。

![wave演算とコピー可能な記号一覧](screenshots/51_graph_wave_calculation.png)

### 結合・分割・サンプリング

**Data > Concatenate… / SplitWave…** で入力順、出力名、ラベル・注記の扱いを指定し、Preview resultで確認します。
通常のConcatenateは同じ長さの1D waveを2Dの列へまとめます。1Dのまま連結するには `/NP` を指定します。
SplitWaveはmatrixの列などを個別waveに分けます。

**Analysis > Resample…** は補間・間引き倍率、次元、フィルタ・window・端点処理を選びます。
shapeとコマンドをプレビューしてから適用します。X/Yの片方だけの変更で長さが合わなくなる場合は先に複製してください。
Resampleは対象waveを更新し、座標間隔も変更します。

![合成waveのResampleフォームと形状preview](screenshots/82_wave_resample.png)

**Rotate** は値と座標の開始値を移動します。**Unwrap** は正のperiodを指定して位相の飛びを補正します。
NaNの位置は残り、欠損の前後でも累積補正を引き継ぎます。

### 統計・平滑化・FFT・Histogram

CommandからWaveStats、Smooth、FindLevel、FFT、Histogramを実行できます。引数は `Help コマンド名` で確認します。
`Smooth 3,signal` はworking waveを更新するため、入力を残すなら先にDuplicateしてください。
FFTは有限値の偶数長1D waveに対応します。Histogramではrange・bin幅・個数とcount/確率密度/累積を区別してください。
確率密度は範囲外の観測も正規化に含むため、限られた範囲の面積が1にならないことがあります。

## 5. グラフ・trace・軸を作る

### macOSでテンプレートから作図する

1. **＋ → テンプレートから作成…** でギャラリーを開きます。名前や分野で絞り込むか、最近使ったもの、お気に入り、自分の図、保存した入力設定から選べます。よく使うものには星を付けます。**⌘K** から図名を検索することもできます。
2. 設定シートに測定ファイル（RASX・XY・CSV・DATなど）をドロップします。**データを確認** で見出しと数値を確認し、必要ならファイルを差し替えます。自動割り当てを確認し、未選択の列を指定します。文書内のウェーブも使えます。
3. 行範囲（1始まり、両端を含む。例 1:50）、単位、凡例を調整します。単位の指定で数値は換算されません。複数系列の表では行番号をドラッグして並べ替え、**全系列に設定をコピー…** で単位・行範囲をそろえて凡例に連番を付けられます。
4. XRDの縦積みでは下から順にスキャンを並べます。2θを省略した行は先頭のスキャンと同じ角度を使います。参照データはCIFまたはピーク表から選びます。CIFを使う場合は測定波長を確認してください。XRD条件マップでは共通の角度格子を持つ2本以上のスキャンと同じ順に、条件値を1つずつ指定できます。
5. バンド、フォノン、XPS成分、ρ–T、Cp–T、ラマンなどは **系列を追加** で増やせます。**プレビュー** で図を確認して **グラフを作成** を押します。

#### 図の調整とパネル配置

- サイドバーの「グラフ」で対象を右クリックし、**グラフを複製** または **グラフを削除…** を選びます。複製した図の書式は個別に変更できます。元のウェーブは共有され、図を削除しても残ります。レイアウトで使用中のグラフは、先にそのレイアウトから外してください。操作は **⌘Z** で取り消せます。
- **外観** で個別の系列を、**軸** で範囲とラベルを、**フィットと注釈** で凡例や注記を編集します。図全体の配色、スタイルキット、仕上げ用レシピ、自動調整、出力前のチェックは **仕上げ** にあります。**⌥⌘C / ⌥⌘V** で書式をコピー・ペーストできます。
- ピンチと **⌘+ / ⌘− / ⌘0** で表示倍率を変えます。単独のグラフではポインタで主軸の座標を読み、矩形ドラッグで軸範囲を変更します。凡例や注釈はドラッグして移動できます。白紙・市松模様・システム背景はプレビュー専用です。**⇧⌘C** でPDF、**⌥⇧⌘C** で600 dpiのPNGをコピーします。
- **＋ → パネルを配置…** で列数、各枠に置くグラフ、空き枠、表示順を指定します。文書にレイアウトを追加・更新するか、記号付きのPDFまたはSVGに直接書き出せます。レイアウトは元のグラフを参照します。X軸とY軸の範囲は個別に連動を指定できます。**軸** で対象パネルを確認し、範囲を適用してください。連動中もラベルの変更は対象パネルだけに反映されます。

#### フィット・統計・信号処理

**解析 → 解析と統計…** で処理を選び、**結果をプレビュー** で確認してから適用します。入力を変えると再プレビューが必要です。適用後は **⌘Z** で取り消せます。

- 曲線フィットでは単独のグラフでトレースとモデルを選びます。フィット範囲と出力曲線の範囲は別々に指定できます。マスクは0以外の有限値を採用し、Y誤差による重み付けも選べます。まず自動推定で残差と係数を確認し、**初期値として使用** から値を調整して必要な係数を固定します。プレビューで残差を間引いた場合も、文書には採用点すべての残差を保存します。
- t検定、分散分析、相関検定、補間、FFTなどでは、案内順に入力ウェーブを選び、新しい出力名を指定します。平滑化は選択した作業用ウェーブを直接変更します。統計・信号処理の実行コマンドは **グラフコマンド**（**⇧⌘K**）から確認できます。

#### 入力設定を再利用する

標準テンプレートまたは保存した自作図を開き、作図前に **入力設定を保存…** を押します。名前を付けると、**図のテンプレート** と ⌘K から呼び出せます。同じ名前で置き換えると設定を更新できます。

次回は新しい測定ファイルを前回と同じ順で追加します。列の並びが変わっても、同じファイル順で見出しが一つだけ一致すれば再選択します。文書内のウェーブはパスで照合します。未選択の列は手動で指定してください。単位、行範囲、追加系列、凡例、配色、規格化も確認してください。測定値やファイルパスは保存しません。CIF、波長、質量は毎回指定します。

**スタイルキット** には線種、マーカーの形・塗り・輪郭、図の寸法、余白、プロット背景色も保存されます。以前のキットに含まれない項目は適用先の設定を保ちます。

表ではセルをクリックし、Shift＋クリックで同じページ内の範囲を選ぶと、列統計を確認してTSVをコピーできます。浮動小数点の1列を選び **マスク** を押すと値をNaNに置き換えます。取り消しが可能です。セル編集はダブルクリック、64列を超える表はインスペクタで列を切り替えます。


### 自作の図をテンプレートにする

Macではグラフまたはレイアウトを選び、**図のテンプレート → 現在の図をテンプレートとして保存…** で名前を付けます。ギャラリーの **自分の図** から開き、ファイルの数値列か文書内のウェーブを割り当てます。行列やテキストは先に文書へ読み込みます。編集後に同名で保存するとひな型を更新できます。以下はWindows・Linuxの操作です。

1. Graph Editorで自由に図を作り、グラフまたはレイアウトを選択します。**グラフ > 現在の図をテンプレートとして保存…** で名前を付けます。組み込みの図の種類に合わせる必要はありません。
2. **グラフ > テンプレートから作図… > マイテンプレート** で保存した名前を選びます。新しいファイルを追加するか、文書内のwaveを選びます。同じwaveを複数の系列やパネルで使う場合、指定は1回です。行列やテキストは先に文書に読み込んでください。
3. 列の候補、単位、行範囲を確認します。列の対応を次回も使うには **設定テンプレートを保存…** を押します。**グラフを作成** で元の図を残したまま新しい図を追加します。図を編集し、手順1で同名保存するとひな型を更新できます。

テンプレートには軸、系列、誤差棒の参照先、注記、挿入図、パネル配置などが含まれます。測定配列は保存しませんが、wave名や注記には試料名が残る場合があります。固定した軸範囲や注記の内容は新しいデータに合わせて確認してください。解析手順は再実行しません。フィット曲線や計算結果には新しい結果のwaveを指定してください。

### グラフ書式テンプレート

1. グラフのサイズ、フォント、軸、線やマーカーを編集し、**グラフ > グラフ書式テンプレート > 現在の書式を保存…** で名前を付けます。
2. 別のグラフを選び、同じメニューの **保存した書式を適用…** で選びます。軸は同名の軸、系列は先頭から順に対応します。余った系列の書式やデータ、軸範囲、ラベルの文字列は変わりません。適用はUndoで取り消せます。
3. 書式を編集して同じ名前で保存すると上書き、別名で保存すると複製できます。不要なものは **保存した書式を削除…** で削除します。テンプレートは端末のユーザー設定に保存されます。

### 標準テンプレート

[全27種類の作図例を画像で比較する](template_gallery/README_ja.md)

初回から27種類を選べます。Windows・Linuxは **グラフ > テンプレートから作図…** の「作図テンプレート」、Macは **＋ → テンプレートから作成…** を開きます。単位が空のwaveには表示された単位を使うため、実際の測定単位を確認してください。完成図は編集し、自分のテンプレートとして別名保存できます。

**カラーパレット**で比較用の5種類（Journal Classic、Nature Muted、CVD Safe、Monochrome + Accent、High Contrast）または順序を表す2種類（Thermal、Sequential Ink）を選びます。温度や圧力で色を変えるときは、先に系列を低い順に並べます。解析画面の配色メニューからも選べます。XRD条件マップは強度に応じた専用の配色です。

既定のJournal Classicでは、単一系列とバンド・フォノンは黒、比較系列は黒・深青・赤の順です。観測点は濃灰、モデルは赤、XPSの背景は灰色の破線です。縦にずらしたラマンスペクトルの強度は任意単位で示します。

Arrhenius図の横軸を1/Tから1000/Tに変更しました。同じデータの傾きは以前の1/1000です。1/Tでの傾きに換算するには新しい傾きに1000を掛けます。保存済みの図は変わりません。

**表示の読み方**

- Windows・Linuxでは「ギャラリーを開く…」で図を検索し、お気に入りや最近使ったテンプレートから選べます。
- 散布図では点を線で結びません。共通のX誤差に `sigma_x`、各系列のY誤差に `sigma_y_1`、`sigma_y_2` などの列を割り当てられます。誤差は対応する軸と同じ単位で、非負の値を指定します。
- XRD条件マップは四辺に外向きの主目盛りと補助目盛りを表示し、非負の強度をViridisで示します。Rietveld表示では観測値の下に相ごとのピーク位置と青い残差を並べます。残差を縮小表示した場合は凡例に倍率を示します。保存値は観測値から計算値を引いた値です。
- 抵抗率、キャリア密度、移動度は、全系列の値が正で最大値が最小値の1,000倍以上のときに縦軸が対数になります。作図後に軸設定から変更できます。
- 比較曲線は実線で描き、ゼロ線などの補助線に薄い破線を使います。XY曲線は80点を超えるとマーカーを省き、全点を結びます。散布図とモデルに重ねる観測点は点のまま表示します。ZFC・FCは系列ごとに磁場が一定のときだけ凡例にその値を表示します。

★ は入力欄に適した候補です。列名と単位を確認してください。逆磁化率では先に温度を選ぶと、同じ試料フォルダまたはファイルの候補を優先します。

| 図 | 入力と自動処理 |
|---|---|
| XRD・母構造との比較 | 2θと強度に加えて、参照ピークの位置と相対強度、またはCIFと測定波長（Å）を指定します。 |
| 逆磁化率、M–H | モル磁化率には同じ試料の `Derived_Chi_emu_mol_Oe` を指定します。生データ用では `Raw_moment_emu`、`Raw_field_oe`、試料質量（mg）、モル質量（g/mol）からχに換算します。どちらも 1/(χ−χ₀) を求めます。1/χの場合や補正済みの入力にはχ₀を空欄または0にします。フィット線は逆磁化率で指定します。M–Hは磁場と磁化を掃引順に描き、最大絶対磁場の10%以内に異なる磁場が2点以上あれば拡大図を付けます。 |
| ρ–T、Cp–T、キャリア密度・移動度 | 温度（K）と換算済みの物理量を指定します。ρとモル比熱は第2系列も追加できます。 |
| MR、Hall | MRはゼロ磁場での抵抗（正値）の平均を基準に変化率を計算します。ゼロがなければ最大絶対磁場の0.5%以内で最もゼロに近い点を使います。Hallは各行の磁場の和が同じ許容範囲内なら信号差を2で割ります。 |
| Arrhenius、3D Mott VRH | T（K）とρ（Ω cm）から、横軸を1000/TまたはT⁻¹⁄⁴、縦軸をln(ρ / 1 Ω cm)とします。 |
| バンド＋DOS、フォノン | 経路座標とエネルギーまたは周波数を指定します。DOSはエネルギー軸を共有する右パネルに描きます。エネルギーはフェルミ準位をゼロとした値を使います。 |
| Nyquist、Raman、XPS | NyquistはRe Zと符号を変えていないIm Zから等縮尺で描きます。Ramanは第2系列を上にずらします。XPSは結合エネルギー軸を反転し、実測−全モデルの残差を下段に描きます。背景と成分は任意です。 |
| Tauc | 光子エネルギー（eV）と吸収係数（cm⁻¹）を指定し、遷移の種類に合わせて直接（指数2）か間接（指数1/2）を選びます。 |

### テンプレートから作図

1. **Graph > テンプレートから作図…** を開き、図の種類を選びます。空のGraph Editorからも同じボタンを使えます。
2. **データファイルを追加…** で CSV・TSV・TXT・DAT・XY・RASX を選ぶか、この画面にドロップします。文書に読み込み済みの1次元数値waveは、そのまま入力候補に表示されます。
3. プレビューで列を確認し、図での役割と単位を指定します。列名から候補を選べる場合は初期表示に反映します。**データ行**を空欄にすると全行を使います。`1:50` は、見出しやコメント行を除いたデータの1〜50行目です。
4. **グラフを作成** を押すと、同じ文書に編集可能な図と作図用waveが追加されます。元のwaveや図を保持し、追加全体を1回のUndoで取り消せます。通常のグラフと同様に編集し、`.mdsg` へ保存または画像・ベクター図に出力できます。

**繰り返し作図する場合** は、入力を割り当てた後に **設定テンプレートを保存…** で名前を付けます。次回は **マイテンプレート** から選び、ファイルを同じ順に追加します。列名（文書内ではwaveのパス）で照合し、単位、行範囲、系列数、凡例の入力値、規格化の設定を再利用します。重複や不一致で空欄になった列は手動で指定してください。Qt版では試料質量、モル質量、相名、測定波長も復元します。試料や測定条件に合わせて値を確認し、CIFは毎回選び直してください。測定データ自体は保存しません。同名で保存すると更新できます。

系列数や参照相数に固定上限はありません。データ容量の制限は引き続き適用されます。

**XRD 縦積み** では、2列の測定ファイルと母構造CIFをまとめてドロップできます。**参照CIFを追加…** からの追加も可能です。下から順にスキャンを確認し、相ごとに測定波長を入力して作図します。

macOS版では縦積み・母構造比較・リートベルト表示で複数の参照CIFを追加できます。測定波長は全相共通です。縦積みと母構造比較は各スキャンの最大値を100に、条件マップは全体の最大値で規格化できます。

| テンプレート | 指定する内容 |
|---|---|
| XYグラフ | X・Y列と単位。Yの不確かさは任意です。 |
| 折れ線の重ね描き・散布図・棒スペクトル | 共通のX列と同じ単位のY列。1つの表から系列数を推定します。 |
| XRD 縦積み | 一つまたは複数の2θと強度。別のファイルを選んだ場合は各スキャンの2θを指定します。凡例名、各スキャンの規格化、参照相を設定できます。 |
| XRD 条件マップ | 2θ・条件値・強度の3列と条件の単位。各条件で共通の2θ点を使います。 |
| XRD リートベルト表示 | 観測・計算済み強度と同じ順序の2θ点、相ごとのBragg位置。観測−計算の残差も追加します。 |
| MPMS ZFC / FC モル磁化率 | 温度 (K)、モーメント (emu)、磁場 (Oe)、試料質量 (mg)、モル質量 (g/mol)。同じ列をZFCとFCに割り当て、異なる行範囲を使えます。 |
| PPMS Cp/T–T² | 温度 (K)、熱容量 (µJ/K)、試料質量とモル質量。選んだ熱容量の不確かさも同じ換算で誤差棒にします。 |

XRDの参照にCIFを使う場合は、相ごとにCIFを選び、測定時の波長 (Å) を入力します。列が見つけにくいテキストは先に **Load General Text…** で形式を指定して読み込むと、入力waveとして選べます。

**Graph > New Graph…** でplot種類、Y wave、X wave（またはScaling）、軸、名前を選びます。複数Y waveを同時に選べます。
**Append Traces / Images…** は現在のグラフへ追加します。**Replace X / Y Waves…** は書式を残してデータを入れ替えます。
**Reorder Traces…** は上がBACK、下がFRONTです。行をドラッグするか、行を選んで上部の上下矢印を押すと並べ替えられます。

ツリーでグラフを選び、**編集 > グラフを複製** または **Ctrl+D** で複製できます。
系列・軸・注記・図形・挿入グラフを引き継ぎ、複製後の外観を個別に編集できます。
両方のグラフは同じworking waveを使うため、waveを編集すると両方に反映されます。
複製は1回のUndoで取り消せます。

左の **Graphs** 一覧でグラフを右クリックし、**グラフを複製**・**グラフ名を変更…**・
**グラフを削除…** を選べます。名前変更は挿入グラフやLayout内の参照にも反映されます。
削除は確認画面を経て、そのグラフの挿入グラフも対象にします。これらの操作もUndo/Redoで戻せます。

![waveからのグラフ作成](screenshots/44_graph_new_graph.png)

traceの右クリックでBrowse、Edit、Hide、Remove、Duplicate、Replace Wave、Modify、Quick Fitなどを選べます。
Removeはtraceだけを除き、waveは保持します。隠したtraceは空白部分の **Show Hidden Trace** から戻せます。

![合成データの系列右クリックメニュー](screenshots/40_graph_trace_menu.png)

メイン画面の現在のplotをGraph Editorで開くと、表示を有効にした全Datasetから生データ・処理済み・利用可能な派生データも **Data** フォルダー内のWaveとして引き継ぎます。グラフに描くのは現在のplotに表示中のcurveだけです。追加Waveは後から確認・計算・グラフ化でき、MDSG保存やIgorへの転送でも保持されます。

同じX Waveを使う場合は、複数のY Waveを選択します。異なるX Waveとの組み合わせは、
組ごとに選んで **Queue selected X/Y pairs** を押します。**Append Traces** でも同じ操作で複数の組を追加できます。
新規作成時に **Create a separate graph for each trace** を有効にすると、トレースごとに別のグラフが作成されます。

### 対象の選択と軸の設定

**Properties** で選んだトレース全体、または軸線・目盛・目盛ラベルは、元の色が見えるように外側の輪郭で囲まれます。軸線、目盛、目盛ラベルをダブルクリックすると、対応する軸の設定が開きます。

**Selected object（選択対象）** はスクロール領域の上部に固定されます。その直下のタブで、軸の範囲、目盛、ラベル、線・マーカー、オフセット、誤差バーなどを切り替えます。
**Axes（軸）** では、単一の軸のほか、**Multiple Selection…（複数の軸を選択）**、全軸、横軸のみ、縦軸のみを選択できます。
異なる設定は **Mixed values（設定値が混在）** と表示されます。変更した項目だけを選択中の全軸へ適用し、1回のUndoで戻せます。

独自の目盛は **Axes > Auto / Man Ticks（自動・手動目盛）** の **User Ticks from Waves（Waveから目盛を設定）** で指定します。
**Locations** に数値Wave、**Labels** に同じ行数の文字列Waveを選びます。
**New From Auto Ticks（自動目盛からWaveを作成）** は、最初に選んだ軸の現在の目盛から2つのWaveを作り、選択中の全軸に適用します。
通常の目盛に戻す場合は **Auto Ticks**、間隔と補助目盛の分割数を指定する場合は **Computed Manual Ticks** を選びます。
軸を選び、**Computed Manual Ticks** に切り替え、**Major interval** と **Minor ticks / major interval** を入力して **Apply** を押します。間隔の再変更や自動目盛への切り替えもできます。保存した手動目盛はグラフを開き直した後も編集できます。
目盛のWaveはMDSG保存やIgorへの出力でも保持されます。


Command Windowで自動目盛からWaveを生成するには `TickWavesFromAxis` を使い、`ModifyGraph userTicks` で軸に割り当てます。

**寸法・余白**でポイント、インチ、センチメートルを選び、プロットの寸法と余白を入力します。表示単位を切り替えても実寸は変わりません。Igorのコマンド `ModifyGraph width`、`height`、`margin` の単位はポイントです。

**トレース → 誤差バー**で誤差バーを有効にし、**オプション…**でX・Yそれぞれの正側・負側に使用する数値Waveを選びます。Waveの代わりに定数・百分率・平方根から誤差を求められます。同じ画面でバーの太さ、キャップの大きさ、線の色、誤差帯、X/Y誤差ボックスを設定できます。Command Windowからは `ErrorBars trace Y,wave=(正側Wave,負側Wave)` と `ErrorBars trace OFF` を使えます。

**トレース → Waveで外観を指定**では、色、マーカーのサイズ・番号、ヒストグラムの棒のパターンをWaveで指定できます。色とサイズの範囲は自動設定と数値指定の両方に対応します。コマンドは `ModifyGraph zColor`、`zmrkSize`、`zmrkNum`、`zpatNum` です。

### traceの表示オフセット

Trace Propertiesの **Offset: X**・**Offset: Y** と **X Multiplier**・**Y Multiplier** で横・縦の表示を調整できます。
表示値は「wave値 × 倍率 ＋ オフセット」です。Igorと同様、倍率0は変更なしを意味します。
グラフの表示だけを変更し、waveの値は変更しません。
traceを **Shift＋ドラッグ** すると縦方向、**Shift＋Alt＋ドラッグ** すると横方向のオフセットを調整できます。
1回のドラッグは1回のUndoで戻せます。グラフ文書の保存やIgorへの出力にも設定が保持されます。

### 誤差棒・表示範囲・複数軸

**Graph > XY Error Bars…** で非対称X/Y誤差wave、線幅、cap、色を指定します。
Trace Propertiesでcapの太さとclipも変更できます。誤差waveの長さをtraceに合わせてください。
**Display points first,last** は元waveを切らずにindex範囲を指定します。表示値exportとQuick Fitもこの範囲を使います。

Trace PropertiesでX/Y軸を別々に選べます。top Xは独立した軸で、bottomのmirrorとは異なります。
左右Y、名前付きfree軸、軸の使用区間・交差位置を設定できます。
画像とtraceの重ね描きでは、画像はbottom/left、traceは選択した軸を使う点を確認してください。

![合成画像と独立top X軸上のtrace](screenshots/78_graph_axis_fidelity.png)

文字X waveはcategory軸になります。**Graph > Date Axis…** は1904年起点の日付・時刻や経過時間を表示します。
日付表示はISO/英語で、OSごとの全書式には対応しません。

### 拡大とcursor

plot内で矩形をドラッグして右クリックし、Expand / Shrink、Horiz / Vertを選びます。
**View All** は全体へ戻します。log軸・逆軸でも使え、Undoできます。
**Graph > Cursor…** はA～Jのcursorをtraceの点へ置き、位置と色を保存します。

![合成データの範囲選択後の拡大・縮小メニュー](screenshots/39_graph_range_menu.png)

## 6. 線・marker・軸・文字の書式

**Properties** で対象を選びます。選択肢とチェックボックスは変更時に、入力欄は **Enter** を押すか、別の欄や項目へ移ると適用します。
範囲や目盛用Waveなど組になる設定は、両方の入力を揃えます。

**Computed Manual Ticks** では基準目盛、間隔、共通の10の指数、小数桁、補助目盛の強調間隔を設定できます。
**Set to auto values** で現在の範囲に合わせた値を取り込み、**Tick Label Tweaks** で桁区切り、ゼロ、指数、単位の表示を調整します。
traceの色、線幅・線種、marker形状・サイズ、塗り・輪郭、表示modeを設定できます。markerや線種は見本から選べます。

![マーカーの図柄による選択](screenshots/48_graph_visual_markers.png)

### 点ごとの色・サイズ・marker

Trace Propertiesのpoint-color、point-size、marker-waveにはtraceと同じ長さのwaveを指定します。
色の範囲・反転・log、ColorScaleを選べます。log色では非正値は表示しません。
RGB直接指定にはN×3/4のchannel waveを使います。これらの設定はline/marker modeで使用してください。

![合成waveによる点別カラーとColorScale](screenshots/80_graph_point_colors.png)

図形の **Fill color** で色を選ぶと塗りつぶしが有効になります。パレット下の **No fill** は、注釈の **Background color** でも選べます。

### 軸・目盛り・グラフの寸法

Axesでrange（両端空欄はauto）、linear/log、major間隔、minor数、tick方向・長さ・太さ、mirrorを変更します。
軸線、label、tick、tick labelの色は個別指定できます。空欄は色の継承です。
Tick / label lower boundとupper boundは目盛り・数値の表示座標範囲で、データや軸rangeは変わりません。

![合成グラフの軸・tickの個別色と表示範囲](screenshots/73_graph_axis_colors.png)

labelの文字、font、サイズ、回転、位置を変更できます。font名は入力するか一覧から選びます。
Graphの既定fontと各軸・注記の個別fontは分けて設定します。
**Geometry** でplot幅・高さ、aspect、marginを調整します。再現性が必要な図にはfontとpoint寸法を明示してください。
Igorの自動文字サイズ・目盛りや未導入fontは、環境によって見た目が変わる場合があります。

![合成データによる座標・フォント・tick設定](screenshots/79_graph_extended_fidelity.png)

![合成データによるIgor形式マーカーとラベル書式の表示](screenshots/35_pxp_markers.png)

## 7. 注記・凡例・描画とマウス操作

### 注記とTag

**Graph > Add Annotation…** または空白部分の右クリックから **TextBox**（テキスト）、**Legend**（凡例）、**ColorScale**（画像の色と値の対応）、**Tag**（データ点に結び付く注釈）を選びます。Tagでは線や矢印、ColorScaleでは参照画像と軸ラベル・目盛を設定できます。既存の注釈はダブルクリックして種類や書式を変更できます。
labelはダブルクリックで文字を編集し、legend/textboxはダブルクリックまたはModifyで詳細編集します。
Text / Frame / Position / Symbolsで文字・行間・枠・背景・shadow・anchor・回転・symbolを指定します。
Changeで確定、Cancelで取り消します。注記は複製もできます。

![テキストと凡例の編集ウインドウ](screenshots/45_graph_annotation.png)

Igorの `\s(trace)` symbolや太字・斜体・上付き・下付きに対応します。
**Graph > Tag…** はtraceの点へ注記を結び付け、arrowとoffsetを指定します。
`\ON`、`\OP`、`\OX`、`\OY` などで名前・index・座標を表示できます。任意式やimageへのTagは未対応です。

![合成データによるオフセット系列・複数の注記・矢印](screenshots/36_pxp_offsets.png)

### 図形を描く

縦のText and Drawツールバーでtext、line/arrow、rectangle、oval/arc、polygon/freehand/Bezierを選びます。
textはクリック、図形はドラッグで作ります。Escで中止します。

![合成データによるText and Drawツールバーと文字・楕円・矢印](screenshots/49_graph_drawing_toolbar.png)

polygonは頂点をクリックし、ダブルクリック・Enter・右クリックで終了します。
Bezierはnodeをクリックし、そのままドラッグして接線を設定します。最後のnodeでダブルクリックまたはEnterで終了します。

![Bezier作成途中のノードと接線ベクトル](screenshots/56_graph_bezier_creation.png)

既存Bezierを選ぶとnode/接線handleを編集できます。Altで反対側の接線から独立させます。
Pointerは選択と移動です。青枠やhandleは編集用で、図のexportには入りません。

![合成データによるBezierのノード・接線ハンドル](screenshots/54_graph_bezier_handles.png)

図形のダブルクリック・右クリックで座標と書式を編集します。Cut / Copy / Clear / Duplicateと **Edit > Paste Drawing** も使えます。

Pointerモードで図形を選び、四隅のハンドルをドラッグするとサイズを変更できます。
対角の隅は固定されます。**Shift** を押すと移動する隅を10ピクセル間隔の描画グリッドへ
スナップし、**Alt** でスナップを一時解除します。**Grid > Snap** が有効な場合も
サイズ変更時にスナップします。Escで操作を中止し、Undoで変更前のサイズへ戻せます。
文字図形のサイズはフォントサイズから設定します。
Layer / Arrangeで重なり順、Gridで表示・snapを調整します。Shiftで水平・垂直に制約し、Altで一時的にsnapを無効にします。
label、legend、textbox、ColorScaleはドラッグで移動できます。移動は1回のUndoで戻せます。
反射指数ラベルもドラッグで移動できます。移動後も元のピークとの関連付けを保ち、ピークからの相対位置を保存します。

![図形の座標・文字・書式の編集画面](screenshots/50_graph_drawing_edit.png)

## 8. 画像・ColorScale・ROI

### 画像の表示と色

New GraphのImage plot、またはAppend Traces / Imagesから2D数値waveを追加します。
RGB/RGBA waveにも対応します。uint8 RGBの範囲は0～255、それ以外は0～65535です。
**Graph > Image Coordinates…** で非一様pixel座標のedge waveを指定できます。
edgeは単調に並び、対応する画像次元より1個多い値を持つ必要があります。

Images Propertiesでcolormap、range、reverse、log、補間、表示を設定します。logのrangeは正値にしてください。
NaN pixelは通常透明です。既存Igor色表の一部は近似色のため、重要な図は色を確認してください。

![Image Colormapのグラデーション見本](screenshots/55_graph_colormaps.png)

ColorScaleをダブルクリックまたはModifyし、Axis Labels / Frame / Position / ColorScale Main / Ticksで調整します。
barの位置・幅・高さ・方向、label、font、major/minor目盛りを設定できます。
画像のlog色とColorScale軸のlog表示は別設定です。ColorScaleのwave指定user ticksや第二軸は未対応です。

![ImageのColorScaleとtick編集](screenshots/47_graph_colorscale.png)

### ROI、profile、積分

**File > Image ROI / line profiles…** でX/Y平均profile、ROI平均、sample sum、物理積分を作れます。
範囲は元waveの座標で指定し、Swap X/Yには依存しません。物理積分には少なくとも2×2の有限値が必要です。

![元Waveの座標に基づくROI・断面抽出](screenshots/67_image_roi.png)

### 閾値とmask

**Data > Rectangular ROI…** は行・列indexの範囲から、内側0・外側1のmaskを作ります。
**Analysis > Image Threshold / ROI Mask…** で画像、manual / Iterative / Otsu、反転、ROI外の扱いと出力先を指定します。
Preview resultで確認します。既定出力は0/255、非有限値は64です。manualでは閾値と等しい値は0側です。
ROI外を元pixelのまま残す場合は型とNaNも保持します。

![合成画像のしきい値設定と出力preview](screenshots/83_image_threshold.png)

## 9. 分布図・Contour

### Box Plot

**Graph > New Graph… > Box plot** で1Dの群wave、または列ごとに群を持つ2D waveを選びます。
Trace Propertiesでquartile、whisker、outlier、notch、raw points、mean、fences、jitterを設定します。
元waveを編集すると統計値も更新されます。横幅・jitterの配置はIgorと完全には一致しません。

![合成データのBox Plotと統計設定](screenshots/81_graph_box_plot.png)

### Violin Plot

**Graph > New Graph… > Violin plot** で群を選びます。
bandwidth、method、kernel、extension、density、side、outline、raw points、mean/median、jitter、色・幅を設定します。
分布比較ではbandwidthとdensityを揃えてください。自動bandwidthや画面上の幅・jitterはIgorと異なる場合があります。

![raw群とKDE設定を持つViolin Plot](screenshots/85_graph_violin.png)

### Contour

**Graph > Contour…** でmatrixの等高線または塗りつぶしを追加します。
自動level、または明示したlevelを使います。塗りつぶしには2個以上の明示levelが必要です。
XYZの三角形分割やIgorの全ラベル・style設定には対応しません。

## 10. fitと仮説検定

### Quick FitとCurve Fitting

**Analysis > Quick Fit** でモデルを選ぶと、現在のグラフへfitを直接追加します。traceの右クリックからも同じ操作ができます。
複数traceがある場合は対象を選びます。**Fit Between Cursors / Selected Region** が有効なら、同じtrace上のA・B間を使います。
カーソルが揃っていない場合は選択矩形、どちらもなければ全範囲です。カーソルfitのXは単調である必要があります。
**Weight From Error Bar Wave** は利用可能なY誤差waveを1標準偏差として重みに使います。不要なら解除してください。
係数と標準誤差はCommand履歴に表示され、fit曲線・residual・条件は文書へ保存されます。追加は1回のUndoで戻せます。
**Add Coefficient Textbox** で結果注記も追加できます。

細かく設定する場合は **Analysis > Curve Fitting…** を開きます。対象・モデル・X範囲・重みに加え、
初期係数、固定する係数の0始まりindex、非zero点だけを含めるmask、全X範囲への曲線延長を指定できます。
初期係数はモデルの順番でcomma区切りにします。空欄なら自動推定です。
Run Quick Fitで計算し、係数・標準誤差・curve・residualを確認してから **Add Fit to Graph** を押します。Stopで中止できます。
line、polynomial（2～10次）、Gaussian、Lorentzian、Voigt、exponential、sin、Hill、Sigmoid、Powerなどを選べます。

![Curve Fittingの曲線・残差・係数確認](screenshots/46_graph_quick_fit.png)

画像には **Analysis > Quick Fit > poly2D… / Gauss2D…** を使います。1枚の数値matrixを選び、
1～4次の全次数多項式、または回転した楕円Gaussianをfitします。結果・residual・係数のwaveを作ります。
結果の画像はNew GraphのImage plotから表示できます。Igorのすべての2Dモデル・制約には対応しません。

### Analysisのwave処理

**Data** はwave作成・編集・整理、**Analysis** は計算・信号処理、**Statistics** は統計・検定です。

- Differentiate / Integrate：waveのX scalingで微分・累積台形積分し、新しいwaveへ出力します。
- Smooth：binomial、boxcar、Savitzky-Golay（2/4次）と端点処理を選びます。working waveを変更し、Undoできます。
- Convolve / Correlate：kernelまたはreferenceを先、signalを後に選びます。線形・非因果・循環、DC除去や自己相関を指定できます。
- Interpolate：Y、必要ならXを選び、linear / cubic spline / PCHIPで等間隔に補間します。Xは厳密単調です。
- Filter：signal、分子係数、IIRなら分母係数を選びます。初期状態はzeroです。
- Resample、Sort、Histogram、FindLevel、Compose ExpressionもAnalysisにあります。Sortは関連waveも同じ順に並べ替えます。
- Image Threshold / ROI MaskはAnalysisへ移動しました。

各画面で入力順を確認し、必要ならMove input up/downで変えます。Preview resultは文書を変更しません。
Do Itで結果を適用します。元のPXPには書き込みません。

**Analysis > Transforms** にはFFT・Inverse FFT、Periodogram、Lomb、MultiTaper PSD、Haar DWT、Morlet CWT、
Wigner-Ville、STFTがあります。FFTの周波数は元waveのsample intervalから決まります。
LombはYの後に厳密に増加するXを指定し、normalized powerを出します。MultiTaperはNW=3・5本のDPSSです。
Haar DWTは2のべき乗長で、係数順は最終approximation、粗いdetailから細かいdetailです。
CWTはscaleを1から指定最大まで、STFTはHann・50% overlapのPSDを使います。
Wigner-Villeはanalytic signalを使い、負の値や交差項も出ます。これらの2D出力はImage plotで表示できます。
方式・正規化・出力配置にはIgorとの差があるため、同じ操作名だけで数値の完全一致を判断しないでください。

![AnalysisメニューとQuick Fit](screenshots/87_analysis_menu.png)

### Statisticsとt検定

**Statistics > T-Test…** で一標本、独立二標本、対応ありを選びます。
平均の帰無仮説、両側/greater/less、alpha、出力名を指定します。独立群では自由度を実数・整数・n1+n2-2から選べます。
一標本CIに対応します。二標本のIgor固有CI、paired CI/自由度modeには対応しません。
独立群は各群の非有限値を除外し、対応あり・相関は両方有限なpairだけを使います。

![t検定の方法・tail・alpha・自由度](screenshots/84_t_test.png)

Statisticsには次の解析もあります。入力waveの役割、method、alpha、tailを画面で確認してください。

| 項目 | 方法・入力 |
|---|---|
| Wave Stats | N・欠損数・平均・SD・SEM・最小/最大・median・sum |
| F-Test / Variances Test | 分散比、Bartlett、Levene（mean / median / 10% trimmed） |
| One-way ANOVA | 標準、Welch、Brown-Forsythe。Igorに合わせた整数DFと実数DFを区別 |
| Two-way ANOVA | 完全なmatrixの反復なし、または均等反復の3D配列。欠損cellには非対応 |
| Correlation Tests | Pearson、Spearman、Kendall。等しい長さのpair |
| Multi-Comparison Tests | Tukey HSD。waveごとの独立群 |
| Normality Tests | Jarque-Bera、Shapiro-Wilk。小標本での近似に注意 |
| Circular Statistics Tests | radiansのRayleigh uniformity。Pは近似値 |
| Chi Squared / Contingency | 観測・期待度数、整数matrixのχ²・Yates・2×2 Fisher |
| Resampling Statistics | 平均のbootstrap percentile CI。回数とseedを指定 |
| Kolmogorov-Smirnov / Two Sample Tests | 二標本KS、標準正規との一標本KS、Mann-Whitney、Wilcoxon、Kruskal-Wallis |
| Waves Average | 同じshape・scalingのwaveの点ごとのmean・SD・SEM |
| ANOVA Power | 自由度・noncentrality・alphaからpowerを計算 |

検定結果はラベル付きwave／tableへ出力します。Pは帰無仮説が正しい確率を表すものではありません。
検定の前提とtailを解析目的に合わせて選び、複数の検定を行う場合は多重性も考慮してください。
MDSの結果表の並びはIgorと同一ではありません。対応していないmethod・optionを黙って置き換えることはありません。

![Statisticsメニュー](screenshots/88_statistics_menu.png)

![統計解析の入力・方法・preview](screenshots/89_statistics_form.png)

## 11. 複数図・inset・Layout

**Graph > Subwindow…** はgraph内へ1階層のinset graphを作ります。
元のgraphとinsetのデータ・軸・文字をそれぞれ調整してください。多重inset、panelやguideには対応しません。

**Graph > Layout…** は複数graphを1ページへ配置します。紙面は612×792 ptで、最大32図です。
各graphの矩形をpointで指定します。元graphを編集するとLayout側も更新されます。
幅、fontサイズ、labelの余白を揃え、Export Figureで仕上がりを確認してください。

![参照graphを紙面座標へ配置したLayout](screenshots/86_graph_layout.png)

## 12. 保存・出力・Igorへ送る・共有

### 編集を保存する

**File > Save Graph Document / Save Graph Document As…** でMDSGを保存します。
working waves、graph、table、編集内容をまとめて保持し、元PXPやIgorがなくても開けます。
既存MDSGへの上書きは可能です。異常終了後は **Recover Graph Document…** から復旧候補を開き、保存してください。

### H5XPとSend to Igor Pro

Save Asの **Igor HDF5 Experiment (*.h5xp)** はworking waves、graphs、注記・図形、tablesをIgor用に出力します。
選択graphだけでなく文書全体が対象です。毎回新しいファイル名を指定します。MDSGの保存先や未保存状態は変わりません。
元のuser procedure、notebook、未対応objectは含めません。編集の原本はMDSGでも保存してください。

Editorの **Send to Igor Pro** ボタンまたはFileメニューは、一時H5XPを生成してIgorで開きます。
メイン画面と同じIgor実行ファイル設定を使います。起動に失敗した場合は、表示されたH5XPをIgorから開くことができます。
転送先でも線・文字・軸・色や未対応項目を確認してください。見た目をそのまま渡す場合はExport Figureを使います。

### 図と数値の出力

**File > Export Figure…** はSave Graphics Fileを開きます。
Sameで元の寸法、Customでcm/mm/in/ptを指定します。SVG/PDF/EPSまたはPNG/JPEG/TIFF/Bitmap、
DPI、背景透明、color/monochrome、保存先を選び、Do Itで保存します。
JPEG/Bitmap/EPSは透明背景に対応しません。EMFとTo Cmd Lineは利用できません。

![生成データを用いたIgor風Save Graphics File](screenshots/38_graph_save_graphics.png)

**File > Export Data…**（Ctrl+E）はCSV/TSVを保存します。trace/imageを選び、表示値かraw値かを指定します。
表示値にはoffset、multiplier、Swap X/Yとtraceの点範囲が反映されます。軸rangeだけではデータを切り詰めません。
各traceにX/Y/誤差の列、画像にX/Y/value（RGBは成分列）が出ます。

![Viewer専用CSV/TSV出力](screenshots/41_graph_export_data.png)

### メイン画面との連携・共有用コピー

メイン画面の **File > Send to Graph Editor** またはgraphと鉛筆のボタンで、現在のplotを独立Editorへ渡せます。
Igorは不要です。以降の編集はメイン画面の解析結果を変更しません。

通常のMDSGには元の実験や注記・sourceが含まれることがあります。
**Create reviewed sharing copy…** で対象graphと必要なwaveだけを選びます。
元PXP、不要wave、wave note、procedure、history、source pathを除いたコピーを作ります。
graphの文字とwave名は残るため、保存前にサンプル識別子などを確認してください。

![共有コピーに含まれるWaveと注記の事前確認](screenshots/68_sharing_copy.png)

## 13. CommandとPythonによる自動化

### Command Window

初回はコマンドウィンドウが折りたたまれています。見出しの矢印で入力欄と出力欄を展開できます。折りたたんでも入力途中の内容と履歴が保持されます。

**View > Command Window / Procedure Window** で開きます。Separate windowで分離、Dock backで戻せます。
閉じてもViewから再表示できます。

![独立表示したCommandとProcedure、明示的なDock backボタン](screenshots/59_command_procedure_separate.png)

Commandへ入力してEnterで実行します。補完候補は矢印とEnterで選び、入力欄下の構文を参考にします。
Up/Downで過去の入力を呼び出せます。出力を右クリックするとコピーや消去ができます。グラフとの境界を上下にドラッグすると高さを調整できます。
`Help`、`Help ModifyGraph` などで対応コマンド・設定を確認します。

![合成データによるCommand Windowと入力候補・書式表示](screenshots/57_command_window.png)

```igorpro
Make/D/N=201 time,signal
SetScale/P x,0,0.05,"s",time
time=x
signal=sin(2*pi*time/3)
Display/N=Signal signal vs time
Label bottom "Time (s)"
Label left "Signal (a.u.)"
```

セミコロンでつないだ複数コマンドは1回のUndoにできます。途中で失敗した入力は適用されません。
GUI編集に対応する操作もCommandへ表示されます。表示記録は自動実行されません。
**Processing history / command recipe…** から再実行可能と表示されたGUI scriptをコピーし、確認して実行できます。

![合成データで線をGUI作成し、対応する描画コマンドを表示](screenshots/62_gui_command_recording.png)

### Python Procedure

編集可能なProcedureタブはPythonです。**Open .py / Save .py / Run All / Run Selection / Stop** を使います。
imported Igor sourceは別の読み取り専用タブで確認します。開くだけでは実行しません。
結果は成功時にまとめて反映され、Stop・例外・実行中の競合編集では適用されません。

![Python Procedure Windowと読み取り専用のIgorソースタブ](screenshots/58_procedure_window.png)

```python
import numpy as np
from mds import wave, graph, transaction

with transaction("Derivative"):
    t = wave("time")
    y = wave("signal")
    d = wave.create("derivative", np.gradient(y.values, t.values))
    g = graph.new("Derivative")
    g.append(d, t)
```

Pythonは用意された科学計算moduleとmds APIを使う制限付き環境です。ネットワークや任意のファイル操作はできません。
入力はworking wavesと明示した入力ファイル、保存はEditorのExportを使います。
初回実行には時間がかかることがあります。利用できる関数と例は **Help > Python / mds Help…** を参照してください。

![検索可能なPython専用ヘルプと詳細mds APIリファレンス](screenshots/61_procedure_help.png)

## 14. Igor / IPFの変換と困ったとき

### コピーを変換して使う

1. **Convert Igor / IPF…** でimported source、貼り付け、Open .ipfから入力を選びます。
2. **Analyze / Convert** を押し、Entry routineと引数（JSON list）を指定します。
3. Diagnostics / limitsとPython previewを確認します。未対応操作は元の行番号とともに表示されます。
4. **Insert into Python (not run)** で編集用コピーを入れます。
5. コード・wave名・単位を確認してから、必要なら **Run All** を押します。

![合成Igor関数の明示変換と未実行のPythonプレビュー](screenshots/71_igor_conversion.png)

変換はIgor全体の互換実行ではありません。対応しない処理は実行できません。
`LoadWave/G` の数値text読み込みとGUIのLoad General Textでは空欄の扱いが異なります。
欠損列のあるCSVはGUIプレビューで確認し、変換後もshape・列順・値・単位を確認してください。

### 入力ファイル・dialog・parameter

実行中のOpen/Dはファイル選択、NewPathはフォルダと対象textファイルの確認を開きます。
入力元は変更しません。CancelまたはStopで中止できます。Input files…で入力を用意することもできます。

![合成マクロが実行中に開くファイル選択](screenshots/74_igor_runtime_file.png)

Prompt / DoPromptは数値・文字・popup入力、DoAlertはメッセージと応答ボタンになります。
parameter panelは初期化後に表示されます。Applyは値を更新し、各ボタンは対応処理を明示実行します。
閉じたparameterはMacro parameters…で開き直せます。

![合成マクロの数値・文字列・選択肢入力](screenshots/75_igor_runtime_prompt.png)

![合成マクロのメッセージと応答ボタン](screenshots/76_igor_runtime_message.png)

![合成macroの数値パラメータと明示callback](screenshots/72_igor_parameters.png)

メイン画面から開く際、試料寸法が未設定でも元データと表示中の曲線は取り込めます。寸法が必要な派生列は、試料情報を設定してから転送してください。

### 読み込みや見た目が合わないとき

- 未対応設定や近似表示はgraphの状態表示・ **Compatibility report…** で確認します。
- 元PXPを残し、MDSGを別名保存してから修正します。font・軸range・Scaling・単位も確認してください。
- H5XPは最新版のMDSで新規出力し、Igor側のエラー行を確認します。
- 見た目の受け渡しにはPDF/SVG/PNG、MDSでの再編集にはMDSGを使います。
- 数値結果が予想と違う場合は、欠損値、範囲、補間・重み・検定条件を確認してください。

## Mac開発版の再作図と共有

保存した入力設定を使うときは、列名、ファイルと凡例の組、単位換算を確認します。例えば250 mVをVに換算すると0.250 Vになります。換算に対応しない単位では入力の単位を使ってください。

グラフ解析で微分・積分・FFTを行うときはプレビューのX列を確認します。不等間隔のデータはFFTの前に等間隔にしてください。画像の領域はX最小、X最大、Y最小、Y最大を入力して断面や積分を抽出できます。加工履歴のコマンドは内容と対象を確認してから実行します。

「共有用コピーを確認」で図とWaveを確認し、別名で保存してください。ラベルや注釈は残ります。Igor Text（.itx）には選択した数値列を出力します。組み図のPDF出力ではページあたりの行数を指定できます。0では1ページに収めます。

グラフ解析のX座標には、作図中の系列、Waveの座標設定、指定した数値列を使えます。

## Macで入力ファイルを差し替える

入力設定にはファイル名から計算した照合用ハッシュと列見出しが保存されます。同じ名前で並び順が変わった場合は一致する列を優先し、別名のファイルでは位置と見出しを照合します。ファイルの内容までは比較しないため、差し替え時は先頭行と凡例を確認してください。

保存した入力設定を使うと、読込元の単位と指定単位が異なる場合に対応する列の数値も変換します。例は °C と K、kbar と MPa、µΩ cm と Ω m です。Oe と T の対応は真空中の μ₀H の換算です。試料内部の磁束密度には使用しないでください。

MacのRietveld図で参照データにピーク列を選んだ場合は、「相を追加」で相ごとにBragg位置の列を指定できます。解析ワークベンチでも相を追加でき、レシピには相ごとの列の割り当てが保存されます。散布図では共通のX誤差と、系列ごとのY誤差を個別に指定できます。
