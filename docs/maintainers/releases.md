# Releases and future online updates / Release・将来のオンライン更新

## English

The publication repository uses the existing `MaterialsDataStudio` Velopack
package id, `win` channel and Windows x64 runtime. This preserves the manual
installer upgrade path. The initial audited baseline remains 0.14.7 in this
new repository; every subsequent published binary change needs a higher version.
Same-version replacement tools from the private development process are not exported.

PRs run the full source, test and publication checks on Python 3.12 and 3.14.
An ordinary main merge runs lightweight publication checks. For official distribution,
dispatch Desktop release from main with the exact version tag
(`gh workflow run release.yml --ref main -f version_tag=vX.Y.Z`).
The workflow resolves the tag to a commit on main, runs the full Python matrix
on that commit, and builds the Windows installer and update package from the same commit
after both jobs succeed. If Actions is unavailable, retain the local validation
results and defer distribution until the hosted build succeeds.

An instruction to implement or push ends at a development branch or PR by default.
It does not authorize publishing a Release or changing the stable update feed.
Only an explicit instruction to formally distribute or update Releases authorizes
publication. Public main requires a PR and successful Python 3.12/3.14 CI against
the up-to-date base, without bypass actors. A CI quota block leaves the PR
unmerged despite successful local checks. Verify CI on the exact release source
before publishing. Draft preparation and publication are distinct steps.

Update the version and highlights in both READMEs in the release PR, alongside
the application version and release notes. Publication checks compare both
README version lines with the application version. After publishing, check
that the generic Latest release links open the new version.

A release is assembled and verified as a draft. It includes Setup, the full
`.nupkg`, `releases.win.json`, corresponding library source, MDS source, standalone
bilingual HTML manuals, optional COD/MP ZIPs, attribution, manifest and SHA256SUMS.
Do not publish a draft with missing sources or a feed pointing to absent packages.

### Include Linux and macOS packages

In the approved publication repository, open **Actions → Desktop release → Run
workflow**. Select `main` and enter the new `vX.Y.Z` tag matching
`packaging/publication.json` in `version_tag`.
Enable `build_linux` for the Linux x86_64 `.tar.gz` and `build_macos` for the
Apple Silicon `.dmg`. Both options default to off. For macOS, configure the
Developer ID Application signing and notarytool secrets listed in the
[native build guide](../cross_platform_en.md).

The workflow requires the full Windows suites on Python 3.12 and 3.14
against the exact tagged commit. It builds each selected native package
on its platform and smoke-tests the frozen app and its Rust library. The DMG must be signed and notarized. Once these jobs succeed, the
workflow packages Windows and publishes the verified draft. Each selected native
package and its `.sha256` appear in the same Release Assets with the matching
source archives and coverage in `SHA256SUMS`. To keep offering a native platform
as new releases replace the latest listing, select it in each release.

The full-package HTTPS feed is now used by v0.15.0 installed Windows copies. Startup checks respect opt-out. Download and apply require consent; auto-apply-on-startup stays disabled. A separate process handles bounded network operations; apply is armed in the GUI process only after all document confirmations and idle checks. Downloads are pinned to the exact version tag, rechecked against that feed and validated by the SDK. Embed bilingual NotesMarkdown in every new feed using --releaseNotes. Never embed a PAT. Source/portable copies need Setup, and pre-0.15.0 users must first upgrade manually.

Before public distribution, resolve `packaging/publication.json` readiness items:
current MP Terms review and a signing plan. The user explicitly selected unsigned distribution on 2026-10-30; only NotSigned or Valid is accepted, never an invalid signature. MP database assets are not distributed pending the pre-redistribution contact. The existing v0.14.7 binaries/tag remain unchanged. Secret keys and
PFX files never enter Git, source archives or release assets.

Only latest should remain listed by default. On a later release, safely transfer
older versioned ApplicationSource/CorrespondingSources assets to latest before
removing the old Release; verify their hashes. A cleanup must not remove a
package used by the active feed or source needed for any still-offered binary.
No automatic historical cleanup is allowed unless those checks succeed.

## 日本語

Velopackの既存package id `MaterialsDataStudio`、channel `win`、Windows x64を維持します。
新しいリポジトリの最初の監査済みbaselineは0.14.7です。それ以降の配布バイナリ変更では版を上げ、
私的開発で使っていた同版差替えツールは公開用に移しません。

PRではPython 3.12・3.14でフルCIを実行します。通常のmainマージ後は軽量な公開用検査を実行します。
正式配布時は `gh workflow run release.yml --ref main -f version_tag=vX.Y.Z` のように、mainからバージョンタグを
指定して Desktop release を実行します。ワークフローはタグがmainの履歴上にあることを確認し、
指しているコミットに対して両方のPythonでフルCIを実行します。両方が成功したコミットからWindowsインストーラと更新パッケージをビルドします。
Actionsを実行できない場合はローカル検査結果を保持し、CIビルドが成功するまで配布を延期します。

「実装して」「pushして」は通常、開発ブランチへの保存またはPR作成までです。
Release公開・安定版更新feedの変更は、「正式配布して」「Releasesを更新して」の明示指示後に行います。
公開用mainはPRと最新baseに対するPython 3.12・3.14のCI成功を必須とし、回避を認めません。
CI利用制限時もローカル検査を行いますが、PRは未マージで保持します。
正式配布前に配布対象ソースのCI成功を確認します。Draftの準備と正式公開を別の段階として扱います。

正式配布のPRで、アプリの版と日英リリースノートとともに、両方のREADMEの現行版と主な変更点を更新します。
公開用検査は日英READMEの版がアプリの版と一致することを確認します。公開後はREADMEの最新版リンクが新しい版を開くことを確認します。

Setup、full `.nupkg`、`releases.win.json`、ライブラリ対応ソース、MDSソース、日英HTMLマニュアル、
任意のCOD/MP、帰属表示、manifestとSHA256SUMSをdraftで検証してから掲載します。
ソース不足や存在しないパッケージを参照したfeedを公開しません。

### Linux版とmacOS版を含める

配布先に設定されたリポジトリで **Actions → Desktop release → Run workflow** を開き、
実行ブランチを `main` にし、`version_tag` に `packaging/publication.json` の版番号と一致する新しい `vX.Y.Z` タグを入力します。
Linux x86_64の `.tar.gz` を含めるには `build_linux`、Apple Siliconの `.dmg` を含めるには
`build_macos` をオンにします。初期値はどちらもオフです。macOS版の配布には
[ネイティブビルドガイド](../cross_platform.md) に沿ってDeveloper ID Application署名と公証のSecretsを設定します。

タグが指すコミットでWindowsのPython 3.12・3.14の全件テストが成功してからビルドします。
選択した各OS上でビルドし、配布アプリの起動と同梱Rustライブラリを検査します。
DMGは署名・公証が必要です。これらのジョブがすべて成功すると、Windows版をパッケージ化し、検証済みのDraftを公開します。
選択したパッケージと `.sha256` は、対応ソースと `SHA256SUMS` とともに同じリリースのAssetsに掲載されます。
最新版の掲載が切り替わるたびに配布を継続するには、対象のプラットフォームを各リリースで選択します。

v0.15.0のWindows導入版はHTTPSのfull feedで更新します。起動時確認は無効化設定を尊重し、取得・適用には確認を挟みます。ネットワークは別プロセスで処理し、適用指示は全保存確認・実行中ジョブの確認後にGUIプロセスから行います。取得先は版付きtagへ固定して再検査し、SDKでhashを検証します。--releaseNotesで新しいfeedに日英NotesMarkdownを埋め込みます。PATは埋め込まず、起動時の自動適用は無効のままです。ソース版・portable版および0.15.0より前の版の初回更新はSetupを使います。

public配布前に `packaging/publication.json` の現行MP規約確認・Authenticode署名方針を解決します。
2026-10-30の明示指示により当面未署名配布とし、NotSignedまたはValidのみ許容します。不正な署名は拒否します。MPのDBは事前連絡が未実施のため配布しません。既存v0.14.7のバイナリ・tagは変更しません。秘密鍵やPFXをGit・ソースZIP・配布assetに入れません。

既定はlatestだけを掲載します。次のRelease作成時は、旧版のMDSソース・対応ソースassetを最新へ移してhashを検証してから旧Releaseを整理します。
稼働中feedの参照先、配布中バイナリの必要ソースを削除しないよう検査し、検査に通らない自動削除は行いません。


## Native package verification / ネイティブ配布物の検証

For changes to packaging and its inputs, an upstream PR runs **Native package
verification**. It collects the Linux x86_64 archive and the Apple Silicon macOS
DMG with checksums as Actions artifacts. The Windows job builds and verifies
Setup and its frozen payload without publishing. The macOS test artifact does not require
Developer ID credentials. Official notarized DMGs still require signing and
notary credentials through the version-tagged release workflow. Only selected
and verified assets get download links in the release notes.

配布設定やビルド入力を変更する公式リポジトリ内のPRでは **Native package
verification** が動きます。Linux x86_64アーカイブとApple Silicon用macOS
DMGを、チェックサム付きのActions成果物として確認できます。WindowsではSetupを
ビルドし、同梱ファイルを公開前に検証します。検証用DMGには
Developer IDの資格情報は不要です。正式なmacOS配布では、版タグを指定する
Releaseワークフローに署名と公証の資格情報が必要です。日英のRelease説明には、
選択・検証された配布物のダウンロードリンクが表示されます。
