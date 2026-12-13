# Materials Data Studio

[English](README.md) | **日本語** · [文書一覧](docs/index.md) · [最新版](https://github.com/tanabe0719/MaterialsDataStudio-public/releases/latest)

XRD・MPMS・PPMSの測定データを読み込み、比較・解析し、独立したGraph Editorで発表・論文用の図を作るデスクトップアプリです。

**現行版：0.18.3 · Windows 11/10 x64・Linux x86_64・macOS 15以降のApple Silicon対応。**

v0.18.3ではSearch–Match、Peak Fitting、Sequential Le Bailのグラフ操作を統一し、Materials Analysisのフィット結果を表で確認できるようにしました。別ウインドウで実行したフィットの結果は、実行した画面で確認・出力できます。MPMSはχT表示に対応します。Graph Editorではトレースや軸の元の色を保って輪郭を表示し、図形・注釈のパレットから塗りつぶしなしを選べます。Windows導入版はアプリ内更新に対応します。Apple Silicon用DMGはDeveloper ID署名とAppleの公証なしで配布します。

この版で新しく保存するセッションは、新形式に対応するv0.15.2以降の版で開いてください。
旧版でも作業を続ける場合は、元ファイルを別に保管してください。

> 監査済みの現行版を起点とし、以前の開発履歴は含みません。

## Windows のインストール・更新

1. **[Releasesの最新版](https://github.com/tanabe0719/MaterialsDataStudio-public/releases/latest)**から `MaterialsDataStudio-v<version>-Setup.exe` を取得します。
2. MDSを終了してSetupを実行し、スタートメニューの **Materials Data Studio** を開きます。
3. インストーラ導入済みの環境では、新しい版のSetupで更新できます。保存済みセッション・設定・外部DBは保持されます。実行PCにPythonや.NETは不要です。

現在のインストーラは**未署名**です。Releaseの `release-manifest.json` でSHA-256を照合できます。
GitHubの **Source code** と `.nupkg` は通常のインストーラではありません。
従来のportable ZIP利用者は、Setupで一度インストールしてください。古いportableフォルダは自動削除しません。
[詳しい導入手順](docs/installation_ja.md)。

Windowsのインストーラ導入版では、起動時に更新を確認し、新しい版があればリリースノートと選択肢を表示します。**更新をダウンロード** の後、**再起動して更新** を選びます。適用前に未保存のセッション・グラフを確認し、**後で** を選べば現在の版を使い続けられます。**今後は起動時にアップデートを確認しない** で自動確認を止め、**Help → 起動時にアップデートを確認** で再度有効にできます。メイン画面・Graph Editorの **Help → アップデートを確認…** は無効化後も利用できます。ダウンロードと適用には確認が必要で、起動時に黙って更新を適用しません。

0.15.0より前の版にはこの機能がないため、最初の導入には最新版のSetupを使用してください。ソース版・portable版もSetupで導入します。設定・保存ファイル・参照DBは保持され、更新確認で測定データを送信しません。

## Linux・macOS

[Releases](https://github.com/tanabe0719/MaterialsDataStudio-public/releases/latest) からLinux x86_64用のアーカイブを取得し、フォルダごと展開して `./MaterialsDataStudio` を起動します。更新時は新版のアーカイブを取得して展開します。

macOS 15以降のApple Siliconでは、Releasesに掲載された `macos-arm64.dmg` を使います。Developer ID署名・Appleの公証なしで配布します。[macOSの導入・更新手順](docs/installation_ja.md#macos-apple-silicon)を参照してください。

## 主な作業画面

データセットの詳細表示、Experiment Treeの絞り込み、プロパティ検索をワークスペースから利用できます。Analysis WorkbenchではレシピのステップとJSONの両方を編集できます。

ウェルカム画面から **材料解析** と **Graph Editor** を開けます。最近使った
ファイルは両方の作業画面で共通です。右上の **ワークスペース** でウィンドウの
切り替えや新規作成、ウェルカム画面への移動ができます。起動画面の設定、
ファイルからの直接起動、タスクバーからの起動は [インストール・起動ガイド](docs/installation_ja.md#mdsの起動) を参照してください。

**作業画面のプレビュー**

![複数の回折パターンとCIFシミュレーションを重ねた材料解析](docs/screenshots/103_portfolio_diffraction.png)

![観測値・計算値・残差を表示した逐次Le Bail精密化](docs/screenshots/105_sequential_le_bail.png)

![応答曲線、回折、転移、ヒートマップを2行2列に配置したGraph Editor](docs/screenshots/104_portfolio_figure.png)

| 画面 | できること |
|---|---|
| XRD | text/XY/DAT/RASX/CIF読込、Cu Kα1/2シミュレーションとfit、arPLS背景、格子調整、全パターン・Le Bail fit、ローカル相検索 |
| MPMS | ZFC/FC・磁場別ブランチ、ブランチ別の表示・スタイル・解析、M–T/M–H、Curie–Weiss fit |
| PPMS | 比熱、低温・Debye–Einstein fit、輸送・VRH、Bridge／ブランチ整理、Custom Plot |
| Graph Editor | 作図テンプレート、wave・table、XY・画像・複数軸、注記・描画、fit・統計、PXP/H5XP読込、H5XP出力とSend to Igor |
| 共通機能 | 元データを保持するセッション、Undo/Redo、日英UI・マニュアル、ライト／ダーク、データとベクター／画像出力 |

Igor互換操作は文書化した範囲に対応します。MDSは独立したアプリであり、Igor Proの代替を保証する製品や公認製品ではありません。

## 任意の参照データベース

Search–Matchは **COD + MP + User CIF** をまとめて検索し、MDS Match Score順に表示できます。
SetupとGitリポジトリに大容量の参照DB本体は含みません。

- **COD**：`COD-Inorganic-2026-07.zip` を取得し、**XRD → Open Phase Search–Match → Reference Databases… → Install / Import ZIP…** で読み込みます。
- **MP**：ローカル索引の読込機能は維持していますが、MDSからMPのDBは配布しません。規約にある再配布前の連絡を行うまで一般配布を保留します。適法に入手した索引のみ使用してください。

[DBの導入とライセンス](docs/reference_databases_ja.md)を確認してください。スコアだけで相の存在を確定せず、測定結果と照合してください。

## マニュアル

| ガイド | 日本語 | English |
|---|---|---|
| メインアプリ | [ユーザーマニュアル](docs/user_manual.md) | [User manual](docs/user_manual_en.md) |
| Graph Editor | [Graph Editorマニュアル](docs/graph_viewer_manual.md) | [Graph Editor manual](docs/graph_viewer_manual_en.md) |
| XRD作図例 | [母構造比較・圧力マップ](docs/graph_examples/README_ja.md) | [Parent structures and pressure maps](docs/graph_examples/README.md) |
| 導入・更新 | [インストール手順](docs/installation_ja.md) | [Setup and upgrades](docs/installation.md) |
| Graph Editor MCP | [作図ガイド](docs/graph_mcp/README_ja.md) | [Local plotting tools](docs/graph_mcp/README.md) |
| ライブラリとソース | [ライセンス・再ビルド](docs/building_and_licenses_ja.md) | [Licenses / rebuilding](docs/building_and_licenses.md) |

アプリの4つのマニュアルは **Help** からオフラインでも開けます。掲載画像は合成データを使用しています。[文書一覧](docs/index.md)。

## ソース・ライセンス・開発参加

MDS自作部分は **MIT** です。外部ライブラリとDBには、それぞれの条件が適用されます。
Releaseには対応ライブラリソース、MDSソース、告知とチェックサムを用意します。[第三者ライセンスの案内](THIRD_PARTY_NOTICES.md)。

ソースから起動する場合：`uv sync --frozen --extra dev` の後、`uv run materials-data-studio`。
解析結果は単位・前提・fit範囲・残差を確認してください。

変更・pushの前に [公開用pushルール / Publication rules](docs/maintainers/publication_policy.md)を確認してください。
[脆弱性の連絡](SECURITY.md) · [開発者向けRelease・更新設計](docs/maintainers/releases.md)。
