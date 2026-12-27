# Materials Data Studio v{{VERSION}}

[English README](https://github.com/{{REPOSITORY}}/blob/main/README.md) · [日本語README](https://github.com/{{REPOSITORY}}/blob/main/README_ja.md)

## English

**Windows 11 x64 / Windows 10 x64 · Unsigned installer.** Close MDS and run the newer Setup to upgrade. Settings, saved sessions and external databases are retained. Python and .NET are not required. Installed copies now support startup checks and in-app updates, with confirmation before downloading and restarting.

**[Download Setup](https://github.com/{{REPOSITORY}}/releases/download/v{{VERSION}}/MaterialsDataStudio-v{{VERSION}}-Setup.exe)** · **[Download COD database](https://github.com/{{REPOSITORY}}/releases/download/v{{VERSION}}/COD-Inorganic-2026-07.zip)** · [Offline manuals](https://github.com/{{REPOSITORY}}/releases/download/v{{VERSION}}/MaterialsDataStudio-v{{VERSION}}-Manuals.zip) · [SHA-256 checksums](https://github.com/{{REPOSITORY}}/releases/download/v{{VERSION}}/{{CHECKSUMS}})

{{DESKTOP_EN}}

### Changes in v{{VERSION}}

- Graph Editor includes 27 built-in figure templates. Choose **Graph → Create Graph from Template…**, assign columns or waves, and check units and row ranges before plotting.
- Save a graph or layout as a reusable figure template, or apply just the fonts, lines, markers and axes with **Graph Style Templates**. Review fixed axis limits and sample names in annotations when changing datasets.
- Apple Silicon Macs now use a SwiftUI workspace for analysis, graph editing and document recovery. Install this version from the DMG. Finder can open XY, RAS and RASX directly in XRD. Choose the official stable channel or the fork in Software Update.
- Windows and Linux use MDS blue for primary actions and gray for hover and selection. Windows Explorer uses distinct icons for .mdss, .mdsg, .xy, .ras and .rasx when MDS is selected as the default app.


On Windows and Linux, click a section title to expand or collapse its settings. On Windows, this release fixes missing RAS and RASX icons when MDS is the default app.

The dataset display button now matches the adjacent icons. In Graph Editor, click the Command Window caption to toggle the panel.

### In-app updates and installation

- At startup, a newer installed-Windows release opens an update offer with release notes. Choose Download update, then Restart and update. Save confirmations are respected; running analyses/procedures and other MDS instances must be closed before applying.
- Select Do not check for updates at startup to disable startup requests; Help → Check for updates at startup restores them. Check for updates from Welcome or the Help menu in Materials Analysis and Graph Editor. Each route displays release notes and links to the exact GitHub release.
- Versions before 0.15.0 must first install this Setup manually. Source/portable copies also require Setup for in-app updates. Settings, sessions and external DBs are retained. Downloads can be cancelled and retried; no measurement data or credentials are sent. No silent apply-on-startup.
- Retains the dependency security fixes from v0.14.8 and ships matching source and license notices.
- Existing scientific analysis features remain available in the updated workspaces.
- Setup is **unsigned**: compare its SHA-256 with `{{CHECKSUMS}}`. A checksum verifies content, not publisher identity. Source code ZIPs and `.nupkg` are not installers. Legacy portable users should install once with Setup.
- COD is optional: import its ZIP through **XRD → Open Phase Search–Match → Reference Databases… → Install / Import ZIP…**. COD data are unchanged; retain CC BY 4.0 attribution.
- **MP database ZIPs are not distributed**, pending the pre-redistribution contact described in MP Terms. Lawfully obtained local MP indexes remain supported. This notice supersedes older MP download instructions.

### Other assets

| Asset | Purpose |
|---|---|
| `...linux-x86_64.tar.gz` | Linux x86_64 app, when included. Extract the archive and run `./MaterialsDataStudio` |
| `...ApplicationSource.zip` | Matching MDS source, build scripts and synthetic test fixtures |
| `...CorrespondingSources.zip` | Exact upstream sources, including LGPL/MPL components |
| `...Manuals.zip` | Offline English/Japanese application and Graph Editor manuals and guides |
| `...full.nupkg`, `releases.win.json` | Complete Velopack package/feed; for the confirmed in-app update flow |
| `REFERENCE_DATABASE_NOTICES*.txt` | Database sources, licenses and attribution |
| `{{CHECKSUMS}}` | Asset inventory and SHA-256 verification |
| `...SourceArchive-01.zip` | Source ZIPs for previous versions, grouped in a single download |

MDS application code is MIT; dependencies and data retain their own licenses. MDS Match Score does not prove phase identity. [Installation details](https://github.com/{{REPOSITORY}}/blob/main/docs/installation.md).

## 日本語

**Windows 11 x64 / Windows 10 x64対応・未署名インストーラ。** MDSを終了して新しいSetupを実行すると更新できます。設定・保存したセッション・外部DBは保持します。Pythonと.NETは不要です。導入版では起動時の確認とソフト内更新を利用でき、ダウンロード・再起動の前に確認します。

**[Setupをダウンロード](https://github.com/{{REPOSITORY}}/releases/download/v{{VERSION}}/MaterialsDataStudio-v{{VERSION}}-Setup.exe)** · **[CODのDBをダウンロード](https://github.com/{{REPOSITORY}}/releases/download/v{{VERSION}}/COD-Inorganic-2026-07.zip)** · [オフラインマニュアル](https://github.com/{{REPOSITORY}}/releases/download/v{{VERSION}}/MaterialsDataStudio-v{{VERSION}}-Manuals.zip) · [SHA-256一覧](https://github.com/{{REPOSITORY}}/releases/download/v{{VERSION}}/{{CHECKSUMS}})

{{DESKTOP_JA}}

### v{{VERSION}}の変更点

- Graph Editorに27種類の標準作図テンプレートを追加しました。**グラフ → テンプレートから作図…** で列やwaveを割り当て、単位と使用行を確認して作図できます。
- グラフやレイアウトを自作テンプレートとして保存できます。フォント・線・マーカー・軸だけを再利用するには **グラフ書式テンプレート** を使います。データを差し替えたら固定軸範囲と注釈中の試料名を確認してください。
- Apple Silicon Macでは解析、作図、文書復元にSwiftUI版の画面を採用しました。今回はDMGから導入してください。FinderからXY・RAS・RASXを直接XRDに追加できます。更新元は公式安定版とforkから選べます。
- Windows・Linuxの主要な操作にはMDSロゴの青、選択やホバーにはグレーを採用しました。WindowsでMDSを既定のアプリにすると、.mdss、.mdsg、.xy、.ras、.rasxを専用アイコンで区別できます。


Windows・Linux版では、見出しの文字をクリックして設定欄を開閉できます。Windows版では、MDSを既定のアプリにしたRAS・RASXファイルの専用アイコンが表示されない問題を修正しました。

データセット表示ボタンを他のアイコンと揃えました。Graph EditorではCommand Windowの文字からも開閉できます。

### ソフト内更新と導入

- Windows導入版では起動時に新しい版があれば、リリースノート付きの更新案内を表示します。更新をダウンロード → 再起動して更新と進みます。保存確認のキャンセルは尊重し、解析・プロシージャの実行中や他のMDS起動中は適用しません。
- 今後は起動時にアップデートを確認しない、で起動時の通信を無効にし、Help → 起動時にアップデートを確認で再び有効にできます。Welcome画面、材料解析・Graph EditorのHelpメニューからアップデートを確認できます。どの経路でもリリースノートと該当版のGitHubページを表示します。
- 0.15.0より前の版からは、最初にこのSetupで手動更新してください。ソース版・portable版も導入が必要です。設定・セッション・外部DBは保持し、ダウンロードはキャンセルして再試行できます。測定データや資格情報を送信せず、起動時の自動適用も行いません。
- v0.14.8の依存ライブラリ修正を維持し、対応するソースと告知を収録します。
- 新しいワークスペースでも既存の解析機能を利用できます。
- Setupは**未署名**です。`{{CHECKSUMS}}` とSHA-256を照合してください。hashは内容の照合用で、発行者の本人確認ではありません。Source code ZIPと `.nupkg` は通常のインストーラではありません。旧portable利用者はSetupで一度導入してください。
- CODは任意です。ZIPを **XRD → Open Phase Search–Match → Reference Databases… → Install / Import ZIP…** から導入します。DB本体は変更せず、CC BY 4.0の出典表示を保持しています。
- **MPのDB ZIPは配布しません。** 規約にある再配布前の連絡を行うまで保留します。適法に入手したローカルMP索引の読込機能は維持します。旧MPダウンロード案内より、この説明を優先してください。

### その他のAssets

| ファイル | 用途 |
|---|---|
| `...linux-x86_64.tar.gz` | 掲載時は、アーカイブを展開してLinux x86_64版を `./MaterialsDataStudio` で起動 |
| `...ApplicationSource.zip` | 対応するMDSソース、ビルド手順、合成テストファイル |
| `...CorrespondingSources.zip` | LGPL/MPL対象を含む、版を固定した公式ソース |
| `...Manuals.zip` | 日英のアプリ・Graph Editorマニュアルとガイド |
| `...full.nupkg`, `releases.win.json` | Velopackのfull更新パッケージとfeed。確認後のソフト内更新用 |
| `REFERENCE_DATABASE_NOTICES*.txt` | DBの出典・ライセンス・帰属表示 |
| `{{CHECKSUMS}}` | 配布一覧とSHA-256 |
| `...SourceArchive-01.zip` | 旧版のMDS・対応ソースのZIPをまとめたアーカイブ |

MDS自作部分はMITで、外部依存とデータには個別条件が適用されます。MDS Match Scoreだけで相の存在を確定しないでください。[詳しい導入手順](https://github.com/{{REPOSITORY}}/blob/main/docs/installation_ja.md)。
