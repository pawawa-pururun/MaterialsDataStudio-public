# Releases and future online updates / Release・将来のオンライン更新

## English

The publication repository uses the existing `MaterialsDataStudio` Velopack
package id, `win` channel and Windows x64 runtime. This preserves the manual
installer upgrade path. v0.17.3 was staged as a private draft from the
reconstructed history. v0.17.4 adds the macOS package to release preparation.
Subsequent published binary changes need a higher version.
Same-version replacement tools from the private development process are not exported.

PRs require publication and safety checks, with test scope selected from the affected files.
An ordinary main merge runs lightweight publication checks. For official distribution,
dispatch Desktop release build from the approved distribution repository's main with the exact version tag
(`gh workflow run release.yml --ref main -f version_tag=vX.Y.Z`).
The workflow resolves the tag to a commit on main and checks for a successful
PR run that tested the exact same Git tree. It uses focused tests when that
evidence is available and full tests otherwise. The Windows, macOS and selected
Linux jobs then build in parallel from the tagged commit. The workflow combines the verified build inputs in an allowlisted artifact.
If Actions is unavailable, retain the local validation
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
bilingual HTML manuals, COD and attribution. Release asset hashes are listed in `release-manifest.json`. Keep the CI checksum files and local SHA256SUMS for verification.
Do not publish a draft with missing sources or a feed pointing to absent packages.

### Include Linux and macOS packages

In the approved publication repository, open **Actions → Desktop release build → Run
workflow**. Select `main` and enter the new `vX.Y.Z` tag matching
`packaging/publication.json` in `version_tag`.
The Apple Silicon DMG is built for every new version. Enable `build_linux`
to include the Linux x86_64 archive (on by default). macOS distribution uses no Developer ID
signature or Apple notarization. The app bundle uses the local ad hoc signature
required to run on Apple Silicon.

After the tagged Windows checks pass on Python 3.12 and 3.14, Actions builds
and verifies the desktop packages on their respective platforms. The macOS job
mounts the finished DMG, verifies the bundle and exercises the packaged app in
offscreen and Cocoa modes. The CI artifact also contains an archive of
the mounted files for local privacy review. The Release includes the DMG and
its checksum, matching sources, and a bilingual download link. The audit archive
and build record are CI evidence and are omitted from the Release assets.

### Verify and stage a draft

Run the workflow from the approved distribution repository. This works with either
repository visibility. Official jobs use GitHub-hosted runners, a fresh dependency
install, and the exact version tag on main. Each platform job verifies the finished
package. The final job checks the Windows feed and signatures, verifies the checksums,
and uploads only the named build inputs. Diagnostic logs and temporary directories
are not included in the official artifact.

1. Download and retain the original `official-release-build` ZIP from the successful run. In the exact tagged checkout, extract its files into `release_assets`.
2. Obtain the checksum-pinned COD data with `python -m scripts.restore_reference_assets`. For a reviewed local seed, pass `--seed-directory PATH`.
3. Run `python -m scripts.publish_release draft --desktop linux --build-archive PATH`. This binds the extracted files to the official ZIP, repository, run and exact tag, and scans every Release asset and the mounted DMG contents against the local privacy policy before uploading. The workflow token is read-only. Draft creation uses the separate maintainer session.
4. After explicit distribution approval, run `python -m scripts.publish_release promote --desktop linux --build-archive PATH --manifest-sha256 DIGEST` with the approved manifest digest. Recheck the Windows feed anonymously once the repository is public.

Keep the original ZIP and the GitHub Actions artifact until promotion completes.

The full-package HTTPS feed is now used by v0.15.0 installed Windows copies. Startup checks respect opt-out. Download and apply require consent; auto-apply-on-startup stays disabled. A separate process handles bounded network operations; apply is armed in the GUI process only after all document confirmations and idle checks. Downloads are pinned to the exact version tag, rechecked against that feed and validated by the SDK. Embed bilingual NotesMarkdown in every new feed using --releaseNotes. Never embed a PAT. Source/portable copies need Setup, and pre-0.15.0 users must first upgrade manually.

Before public distribution, resolve `packaging/publication.json` readiness items:
current MP Terms review and a signing plan. The user explicitly selected unsigned distribution on 2026-10-30; only NotSigned or Valid is accepted, never an invalid signature. MP database assets are not distributed pending the pre-redistribution contact. The existing v0.14.7 binaries/tag remain unchanged. Secret keys and
PFX files never enter Git, source archives or release assets.

Keep the latest Release listed with its versioned assets. The current version's
`SourceArchive-01.zip` and any additional parts carry earlier application and
corresponding-source ZIPs. The release tool verifies the ZIPs byte for byte
and verifies the uploaded archive hashes before retiring a previous Release.
Keep packages in the active feed available and retain matching source.

## 日本語

Velopackの既存package id `MaterialsDataStudio`、channel `win`、Windows x64を維持します。
再構築した履歴からv0.17.3を非公開ドラフトにし、v0.17.4の配布準備でmacOS版を追加します。配布バイナリを変更する場合は版を上げ、
私的開発で使っていた同版差替えツールは公開用に移しません。

PRでは変更範囲に応じてPython 3.12・3.14の検査を実施します。通常のmainマージ後は軽量な公開用検査を実行します。
正式配布時は `gh workflow run release.yml --ref main -f version_tag=vX.Y.Z` のように、mainからバージョンタグを
指定して、承認済みの配布リポジトリで Desktop release build を実行します。ワークフローはタグがmainの履歴上にあることを確認し、
同じGitツリーがPRで検証済みならタグ側では重点検査を行い、証跡がなければ全件テストを実行します。
タグの検査が成功した後、Windows、macOS、選択したLinuxのビルドを並列で行い、配布物をCI成果物に集約します。
Actionsを実行できない場合はローカル検査結果を保持し、CIビルドが成功するまで配布を延期します。

「実装して」「pushして」は通常、開発ブランチへの保存またはPR作成までです。
Release公開・安定版更新feedの変更は、「正式配布して」「Releasesを更新して」の明示指示後に行います。
公開用mainはPRと最新baseに対するPython 3.12・3.14のCI成功を必須とし、回避を認めません。
CI利用制限時もローカル検査を行いますが、PRは未マージで保持します。
正式配布前に配布対象ソースのCI成功を確認します。Draftの準備と正式公開を別の段階として扱います。

正式配布のPRで、アプリの版と日英リリースノートとともに、両方のREADMEの現行版と主な変更点を更新します。
公開用検査は日英READMEの版がアプリの版と一致することを確認します。公開後はREADMEの最新版リンクが新しい版を開くことを確認します。

Setup、full `.nupkg`、`releases.win.json`、ライブラリ対応ソース、MDSソース、日英HTMLマニュアル、
CODと帰属表示をドラフトで検証してから掲載します。Releaseに掲載する配布物のSHA-256は `release-manifest.json` に集約し、個別のチェックサムとSHA256SUMSはビルド・監査用に保持します。
ソース不足や存在しないパッケージを参照したfeedを公開しません。

### Linux版とmacOS版を含める

配布先に設定されたリポジトリで **Actions → Desktop release build → Run workflow** を開き、
実行ブランチを `main` にし、`version_tag` に `packaging/publication.json` の版番号と一致する新しい `vX.Y.Z` タグを入力します。
今後の正式配布用ビルドにはApple Silicon用DMGが含まれます。Linux x86_64版も同梱する場合は
`build_linux` を有効にします（既定で有効）。macOS版はDeveloper ID署名・Appleの公証なしで配布します。
アプリ本体にはApple Siliconで動かすためのアドホック署名が入ります。

タグが指すコミットでWindowsのPython 3.12・3.14の検査が通過した後、
各OS上でビルド・検証します。macOSでは完成したDMGをマウントし、アプリの署名と
オフスクリーン・Cocoaでの起動を検査します。マウントした内容はローカルで機密情報検査を
行うため、許可するファイルを絞ったCI成果物にも収録します。ReleaseにはDMGとチェックサム、対応ソース、
日英のダウンロードリンクを掲載します。監査用アーカイブとビルド記録はCIの証跡として扱います。

### ドラフトの作成と確認

配布リポジトリの可視性にかかわらず、同じワークフローを使用します。
公式ビルドはGitHubホストの新規ランナーで、承認済みタグから依存関係を入れ直して実行します。
各OS上で完成パッケージを確認し、最終ジョブではWindowsの更新フィードと署名情報、
チェックサムを照合します。必要な配布用ファイルと証跡を明示してアップロードします。
診断ログや一時ディレクトリは公式成果物に含めません。

1. 成功したCI実行から `official-release-build` の元ZIPを取得して保管し、正規タグの作業コピーの `release_assets` に展開します。
2. `python -m scripts.restore_reference_assets` でハッシュを照合したCODを取得します。審査済みのローカル保管先を使う場合は `--seed-directory PATH` を指定します。
3. `python -m scripts.publish_release draft --desktop linux --build-archive PATH` を実行します。GitHub上の成果物、元ZIP、ビルド記録、実行元リポジトリ、タグ、展開ファイルを照合します。ローカルの機密情報ルールで配布物全体とDMGの中身を検査してから、メンテナの認証でドラフトを作成します。
4. 正式配布が明示的に承認されたら、`python -m scripts.publish_release promote --desktop linux --build-archive PATH --manifest-sha256 DIGEST` に審査済みのマニフェストハッシュを指定します。Public化後は未ログイン状態でWindows更新フィードを再確認します。

公開完了までは元ZIPとGitHub上のCI成果物を保管してください。

v0.15.0のWindows導入版はHTTPSのfull feedで更新します。起動時確認は無効化設定を尊重し、取得・適用には確認を挟みます。ネットワークは別プロセスで処理し、適用指示は全保存確認・実行中ジョブの確認後にGUIプロセスから行います。取得先は版付きtagへ固定して再検査し、SDKでhashを検証します。--releaseNotesで新しいfeedに日英NotesMarkdownを埋め込みます。PATは埋め込まず、起動時の自動適用は無効のままです。ソース版・portable版および0.15.0より前の版の初回更新はSetupを使います。

public配布前に `packaging/publication.json` の現行MP規約確認・Authenticode署名方針を解決します。
2026-10-30の明示指示により当面未署名配布とし、NotSignedまたはValidのみ許容します。不正な署名は拒否します。MPのDBは事前連絡が未実施のため配布しません。既存v0.14.7のバイナリ・tagは変更しません。秘密鍵やPFXをGit・ソースZIP・配布assetに入れません。

最新のReleaseに現行版の配布ファイルを掲載します。旧版のMDSソースと対応ソースは現行版名の
`SourceArchive-01.zip` などにまとめ、元の各ZIPとアップロード後のアーカイブのハッシュを
照合してから旧Releaseの掲載を終了します。稼働中の更新フィードの参照先と対応ソースを保持します。


## Native package verification / ネイティブ配布物の検証

For changes to packaging and its inputs, an upstream PR runs **Native package
verification**. It collects the Linux x86_64 archive and the Apple Silicon macOS
DMG with checksums as Actions artifacts. The Windows job builds and verifies
Setup and its frozen payload without publishing. Both the PR and release
workflows verify the finished macOS DMG on Apple Silicon. Actual Release links
are generated from the set of verified packages.

配布設定やビルド入力を変更する公式リポジトリ内のPRでは **Native package
verification** が動きます。Linux x86_64アーカイブとApple Silicon用macOS
DMGを、チェックサム付きのActions成果物として確認できます。WindowsではSetupを
ビルドし、同梱ファイルを検証します。PRと正式配布用ビルドの両方で最終DMGをApple Silicon上で検証し、
Release説明には検証済みの配布物へのリンクを日英で掲載します。

## macOS development builds and prereleases / macOS開発版のビルドと配布

### English

Run **Actions → macOS development build** from `main` and enter a version such
as `0.17.5-dev.1`. With `publish` enabled (the default), Actions checks the
exact source, builds and verifies the Apple Silicon DMG, and publishes the
verified files as a GitHub prerelease. The mounted-image audit stays on the
build runner. For a successful build-only run from `main`, enter its numeric
Actions run ID in `existing_run` to verify and publish that same DMG.

The macOS app records the update repository at build time. Actions uses the
repository that runs the build when it is an approved update source.
Local or private build repositories default to `tanabe0719/MaterialsDataStudio-public`.
Set `MDS_MAC_UPDATE_REPOSITORY` to the intended approved repository when building
in a separate checkout for distribution.

Set `publish` to false for a build-only run. To keep private review inputs
for manual publication, also enable `release_candidate` in a private build
repository. Apple Silicon maintainers can prepare equivalent inputs locally.

    uv sync --frozen --extra dev
    uv run --no-sync pytest -q tests/integrations/test_macos_updates.py tests/gui/test_macos_workspace.py
    uv run --no-sync python scripts/build_desktop.py --macos-dev-version 0.17.5-dev.1 --macos-audit --output release_assets

For manual publication, create the immutable tag
`v0.17.5-dev.1` on the exact built commit in the approved publication repository.
Use the audited artifacts and bilingual notes to prepare a draft. Promotion
requires explicit distribution authorization and the SHA256SUMS digest printed
by the draft command.

    uv run python -m scripts.publish_macos_development draft 0.17.5-dev.1 --notes /path/to/bilingual-notes.md
    uv run python -m scripts.publish_macos_development promote 0.17.5-dev.1 --sha256sums-digest APPROVED_DIGEST

The prerelease provides the Apple Silicon DMG, checksums, and corresponding and
application sources. macOS clients list published development prereleases for
manual selection. Stable publication carries older Mac DMGs and their checksums
forward along with corresponding sources before cleaning up older stable
Release entries, so they remain selectable. Preserve development prereleases
and their assets while offering those versions.

### 日本語

**Actions → macOS development build** を `main` から開き、
`0.17.5-dev.1` のような版番号を指定します。既定の `publish` を有効にしたまま
実行すると、対象ソースとApple Silicon用DMGを検証し、検証済みの配布物を
GitHubプレリリースに掲載します。マウントした中身の監査ファイルはビルドランナー上
で扱います。すでに `main` でビルドに成功したDMGを再利用する場合は
`existing_run` にそのActions実行IDを指定します。

macOSアプリはビルド時に更新元を記録します。Actionsでは、ビルドを実行する
リポジトリが対応する更新元なら、そのリポジトリを使います。ローカルや非公開リポジトリで
実行する場合の既定値は `tanabe0719/MaterialsDataStudio-public` です。別の作業コピーで
配布用ビルドを作る場合は、`MDS_MAC_UPDATE_REPOSITORY` に配布先として使う対応リポジトリを
指定します。

ビルドだけを行う場合は `publish` を無効にします。手動公開用の監査成果物も
残す場合は、非公開ビルド用リポジトリで `release_candidate` を有効にします。
Apple Silicon Macでも、上記のコマンドで手動公開用の配布物を準備できます。

手動で公開する場合は、ソースとmacOS実機の検査に合格したコミットに、配布先で
`v0.17.5-dev.1` のような版付きタグを作ります。監査済みの配布物と日英リリースノートを
使い、上記の `draft` コマンドでドラフトを準備します。配布の明示承認後に、
ドラフト作成時に表示されたSHA256SUMSのハッシュを指定して `promote` を実行します。

開発版はApple Silicon用DMG、チェックサム、対応ソース、アプリソースを含む
プレリリースとして公開され、macOSの手動更新で選べます。stableの正式配布では
旧版のmacOS用DMGとチェックサムを対応ソースとともに最新Releaseへ移してから、
旧stableのReleaseを整理します。開発版を選択可能にしておく間は、対応する
プレリリースと配布物を保持します。
