# インストール・更新・検証

[English](installation.md) | [文書一覧](index.md)

## 動作環境

Windows 11 x64 / Windows 10 x64。ユーザー単位でインストールします。
アプリの実行にPython環境、Igor Pro、.NETは不要です。Send to Igorを使用する場合は、利用者自身のライセンス済みIgorが必要です。

## 導入と更新

1. [最新版Release](https://github.com/tanabe0719/MaterialsDataStudio-public/releases/latest)から `MaterialsDataStudio-v<version>-Setup.exe` を取得します。
2. セッションを保存してMDSを終了し、Setupを実行します。スタートメニューからMDSを起動します。
3. 次の版へは新しいSetupを実行して更新します。パッケージの識別子は維持され、インストーラ導入済みの環境を更新できます。
   設定・セッション・任意の参照DBはアプリ本体と分離して保持します。

現在のインストーラは未署名です。`release-manifest.json` でファイルのSHA-256を照合できますが、hashだけで発行者の署名を確認できるわけではありません。
Windowsの警告を発行者の証明として扱わないでください。従来のportable ZIPフォルダはSetupで自動削除しません。
インストール先を切り替える前に作業を保存してください。

## macOS (Apple Silicon)

対象はmacOS 15以降のApple Silicon搭載Macです。macOS版を含むReleaseには
`MaterialsDataStudio-v<version>-macos-arm64.dmg` が掲載されます。

1. [Releaseページ](https://github.com/tanabe0719/MaterialsDataStudio-public/releases/latest)からDMGと `release-manifest.json` を取得します。ターミナルで `shasum -a 256` に続けてDMGのパスを指定し、表示された値を照合します。
2. DMGを開き、**Materials Data Studio.app** を **アプリケーション** にコピーします。
3. コピーしたアプリを開きます。macOS版はDeveloper ID署名とAppleの公証なしで配布します。開発元を確認できず起動が止まった場合は、入手元とチェックサムを確認したうえで、**システム設定 → プライバシーとセキュリティ → このまま開く** からアプリ単位で許可します。管理下のMacではこの操作が制限される場合があります。 [Appleサポート](https://support.apple.com/ja-jp/102445)

v0.18.3以前では、最初の更新時に新しいDMGからアプリを置き換えてください。
アプリ内更新を使うには、**アプリケーション** や **~/Applications** など書き込み可能なフォルダにコピーしてください。

## MDSの起動

既定ではウェルカム画面が開き、各作業画面と最近使った文書にアクセスできます。
macOSでは **設定… → 一般 → 起動時** で起動先を選べます。作業中は **ファイル → ワークスペース** で起動画面に戻れます。
Windows・Linuxではウェルカム画面の **起動時の画面** または **環境設定 → 起動** から、直接起動、
最後に使った作業画面、前回のウィンドウと保存済み文書の復元を選べます。
異常終了時の未保存作業は復旧センターで扱います。

`.mdss` は材料解析、`.mdsg`・`.pxp`・`.h5xp` はGraph Editorで開きます。
Igorファイルはウェルカム画面で選ぶか起動時にパスを指定します。既定アプリは変更されません。

```powershell
MaterialsDataStudio.exe --welcome
MaterialsDataStudio.exe --analysis
MaterialsDataStudio.exe --graph
MaterialsDataStudio.exe --graph "Figure.mdsg"
```

ソース版では `python -m materials_data_studio` に同じ引数を指定できます。
ファイルと作業画面の指定がある場合はファイル形式を優先します。Windowsでは導入版
MDSのタスクバーアイコンを右クリックすると、材料解析・Graph Editor・ウェルカム画面を
開けます。起動中は対象を開くか前面に出します。別プロセスで開くには
`--new-instance` を指定してください。

## Assetsの選び方

| ファイル | 用途 |
|---|---|
| `...Setup.exe` | MDSの導入・手動更新 |
| `...macos-arm64.dmg` | Apple Siliconでの導入・手動更新 |
| `COD-....zip` | 任意のCOD参照DB |
| MPのDB | 配布は保留中。適法に入手したローカル索引のみ利用 |
| `...Manuals.zip` | 日英のオフラインHTMLマニュアル |
| `...ApplicationSource.zip` / `...CorrespondingSources.zip` | MDS本体と外部ライブラリの対応ソース |
| `release-manifest.json` | ReleaseファイルのSHA-256一覧 |
| `...full.nupkg` / `releases.win.json` | 開発者・将来のupdater用。通常の導入には使いません |

例：`Get-FileHash -Algorithm SHA256 .\MaterialsDataStudio-v0.18.4-Setup.exe`。
表示された値を `release-manifest.json` 内の該当ファイルの `sha256`と比較します。

## ソフト内での更新

macOSではメニューバーの **Materials Data Studio → 設定… → 一般 → ソフトウェアアップデート** を開きます。
アプリメニューの **アップデートを確認…** からも確認できます。
Macでは「設定 → 一般 → ソフトウェアアップデート」で更新元を選べます。`tanabe0719` では現在より新しい公式の最新安定版を案内します。`pawawa-pururun` では開発版や旧版も選べます。更新前に作業を保存してください。旧版では新しいファイルを開けない場合があります。

Finderで `.xy`、`.ras`、`.rasx` を選び、「このアプリケーションで開く → Materials Data Studio」を選択します。作業中のセッションやグラフを残したまま、XRDに測定を追加します。複数列のテキストでは角度と強度の列を確認してください。形式ごとに既定のアプリを変更する場合は「情報を見る → このアプリケーションで開く → すべてを変更」を使います。

**アップデートをダウンロード** を選ぶと、ダウンロード後に検証が行われます。
開いている書類をすべて保存し、同じアプリを複数起動している場合はほかのアプリを終了してください。
**インストールして再起動…** を選び、確認すると更新が完了します。
この設定項目のない旧版からの初回更新は、新しいDMGから手動で行ってください。

Windowsのインストーラ導入版では、起動時に更新を確認し、新しい版があればリリースノートと選択肢を表示します。**更新をダウンロード** の後、**再起動して更新** を選びます。適用前に未保存のセッション・グラフを確認し、**後で** を選べば現在の版を使い続けられます。**今後は起動時にアップデートを確認しない** で自動確認を止め、**Help → 起動時にアップデートを確認** で再度有効にできます。メイン画面・Graph Editorの **Help → アップデートを確認…** は無効化後も利用できます。ダウンロードと適用には確認が必要で、起動時に黙って更新を適用しません。

0.15.0より前の版にはこの機能がないため、最初の導入には最新版のSetupを使用してください。ソース版・portable版もSetupで導入します。設定・保存ファイル・参照DBは保持され、更新確認で測定データを送信しません。
[任意のDBの導入](reference_databases_ja.md)。
