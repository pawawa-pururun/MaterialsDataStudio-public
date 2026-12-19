# Publication and push policy / 公開用pushルール

## English

1. **Destination and visibility.** Only `tanabe0719/MaterialsDataStudio-public`
   is the approved publication destination. Public visibility was explicitly authorized on 2026-10-30 after final checks, with MP database assets withdrawn and unsigned distribution disclosed. A normal user request
   to push does not authorize changing visibility. Do not add its remote to the
   private-history development checkout.
2. **History boundary.** Export the allowlisted current working files with
   `scripts/export_publication.py`. The publication repository starts at one
   root containing `.publication-root`; do not merge private ancestors, old tags,
   Actions logs, audit captures, user sessions or research inputs. Later commits
   extend this clean history normally. No `--mirror`, `--all`, force pushes, tag
   rewrites or hook bypasses.
3. **Local gates.** Install `git config core.hooksPath .githooks`. Before push,
   run `python -m scripts.validate_publication`; its cached result is bound to the
   content fingerprint. The pre-push hook checks the exact destination, clean
   history, forbidden files, workflow SHA pins, bilingual documentation, validation
   fingerprint and a pinned Gitleaks scan. Version tags can identify the current
   stable version or a macOS development build `vX.Y.Z-dev.N` of the audited source.
   The hook supports Windows x64 and
   Linux x86_64. Do not suppress errors.
   The hook also pins the repository ID and audited Git root and inspects
   outgoing snapshots with a local privacy policy. Keep `rules.json` outside
   Git under `MaterialsDataStudio/PublicationPrivacy` in local application
   data, or use `MDS_PUBLICATION_PRIVACY_RULES` to point to a separate local
   file. The JSON contains `literals`, optional `patterns` and
   `reviewed_ocr_sha256`. Record screenshot hashes after local OCR and
   provenance review. Keep identifiers and raw scan results out of CI.
   With the owner's authorization, the existing SwiftUI review branch can use a
   local review of every outgoing commit for compound compositions and measured
   data. Point `MDS_SWIFTUI_PUSH_REVIEW` to an outside-checkout JSON file containing
   `repository`, `ref`, `previous` and `head` plus `compound_compositions_absent`
   and `measured_data_absent` set to `true` after review. The hook checks the exact
   push range and accepts regular text source, workflow and documentation changes.
   For an existing same-fork development PR to main, set `MDS_ACTIONS_PR` to its
   number for one push to delegate tests to Actions. Verify the updated PR checks
   before merging. This mode retains history, privacy and secret scans and cannot
   be used on upstream, new branches or tags. It creates no local test certificate.
4. **Checks.** The validation runner executes the full tests (reusing a hashed successful result only when application/test/data/Python inputs are unchanged), Ruff, source/test
   Pyright, static publication checks and documentation links. New behavior needs
   relevant tests. A GitHub quota block may use the same successful local checks;
   record it, do not claim remote CI passed. CI repeats publication checks. Local
   hooks can be bypassed by Git itself, so owner review and server-side protection
   remain necessary; these are workflow controls, not an absolute security boundary.
5. **Privacy.** No actual user paths, account/host names, unpublished measurements,
   private procedures, sessions, API tokens, keys, credentials, caches, raw DBs,
   local environments or unreviewed screenshots. Synthetic fixtures are explicitly
   allowlisted. New/changed PNGs need a privacy review; a hash match only reuses
   an already reviewed image, not an automatic copyright clearance.
6. **Rights.** Preserve component copyright/license notices, match source archives
   to actual binary versions, and keep LGPL replacement/rebuild rights. Treat
   COD/MP licenses separately from MIT. Recheck every MP record's original license
   and reject BY-NC/unknown/GNoME when rebuilding the distributable index.
7. **Bilingual user material.** Update both READMEs, paired installation/data/source
   guides, corresponding application manuals and release sections together. Keep
   user instructions organized by tasks and put development details here.
8. **Release immutability.** Verify the exact pushed tag, source correspondence,
   installer contents, library notices/sources, database notices, full `.nupkg`,
   `releases.win.json` and checksums in a draft before publishing. Existing
   published assets and version tags must not be replaced. Use a new higher version.
   Build the Apple Silicon DMG in the same tagged CI run. Disclose the absence
   of Developer ID signing and Apple notarization, and scan the mounted contents
   before any release upload.
9. **Future updates.** Keep `packId=MaterialsDataStudio`, `channel=win`, Windows
   x64. Publish a complete full package so users can upgrade from old versions
   without a delta chain. Startup checks and user-confirmed downloads/application
   were explicitly authorized for v0.15.0. Respect opt-out and keep automatic
   apply-on-startup disabled. Never ship a PAT or private repository credential. Avoid build
   artifacts on ordinary source pushes; release artifacts must include sources.
10. **Latest-only listing.** List the current version's assets on the latest Release.
    Preserve the previous application and corresponding-source ZIPs inside
    the current version’s source archives. Verify the original checksums and
    the uploaded archives before retiring the previous Release. Keep active
    feed targets and honor source retention duties.
11. **Before public visibility.** Resolve and record the pending MP current-Terms
    review and signing plan. Enable available secret protection/private reporting,
    restrict Actions/write permissions and branches/tags, and repeat the audit.
    A maintainer cannot turn readiness flags on without evidence. Visibility
    changes always require a separate explicit user instruction.
12. **Dependency security.** Before each release, review completed dependency-graph
    results against the exact locked and frozen versions. An empty response before
    the first scan finishes is not clearance. Address reported affected dependencies
    and refresh their notices/sources; verify shipped implementations and certificate
    data, not only version metadata. Rebuild with a higher version; never dismiss
    alerts merely to make the repository appear ready.

13. **Development versus distribution.** An instruction to implement or push
    authorizes a development branch or pull request, not Release publication.
    Publish only after an explicit instruction to formally distribute or update
    Releases. Public `main` requires a pull request and successful GitHub Actions
    checks `test (3.12)` and `test (3.14)` against the up-to-date base. No direct
    pushes or bypass actors. Independent review approval is not required for this
    individually maintained project. CI quota failures still require local checks
    but leave the PR unmerged; never weaken the required CI rule. Keep the stable
    Release and update feed unchanged during development. Before formal publication,
    require successful CI on the exact release source, build official Windows
   artifacts in GitHub Actions, and verify the draft assets.

    PRs run publication and safety checks on every change. Windows 3.12 runs
    compact, change-specific regressions. Windows 3.14 and Linux retain
    security and platform smoke tests. macOS checks Cocoa and desktop
    integration. The full Windows 3.12 suite and 80% coverage check are
    available on demand. Scheduled CI uses the compact checks. Renderer
    changes run visual baselines on Windows 3.12, and the large-session
    allocation check also runs independently of the visuals.

    Main-branch pushes run lightweight publication checks. Tagged releases
    keep the audit and safety checks. Exact matching PR evidence, including
    both successful Windows jobs, allows the shorter release test scope.
    When evidence is missing or expired, run baseline and representative
    scientific regressions on the tag before building official packages in
    parallel. In all cases verify the completed packages and update feed.

The release audit scans the members of corresponding-source archives. For an
unreadable image or malformed archive in an upstream test directory, it scans the
raw bytes and text after verifying the upstream archive against the pinned
SHA-256. Application images still require their normal image and provenance checks.

## 日本語

開発フォーク内の既存の `codex/` ブランチから同じフォークのmainへのPRを更新するときは、push時だけ `MDS_ACTIONS_PR` にPR番号を指定してテストをActionsに委ねられます。マージ前に更新後のCI結果を確認してください。履歴・個人情報・秘密情報の検査は維持し、ローカル合格記録は作成しません。上流、新規ブランチ、タグには使えません。

1. 既定の送信先は `tanabe0719/MaterialsDataStudio-public` のみ。2026-10-30に最終検査後のpublic化が明示許可された（MPのDB配布は撤回、未署名と明記）。通常のpush・Release指示を可視性変更の許可と解釈しない。開発履歴のあるツリーに公開用remoteを追加しない。
2. allowlist方式のexportを使用し、`.publication-root` を持つ単一のroot commitから履歴を始める。以降は通常のcommitを重ねる。私的履歴・旧タグ・監査原文・研究データを持ち込まない。mirror/all/force、タグ上書き、hook回避は禁止。
3. `.githooks` を設定し、`scripts/validate_publication.py` を実行する。内容fingerprintが一致する結果だけ再利用する。pre-pushで送信先・履歴・禁止ファイル・workflow SHA・日英文書・検証記録・Gitleaksを確認する。タグは現行stableまたは監査対象ソースのmacOS開発版 `vX.Y.Z-dev.N` を指定できる。フックはWindows x64とLinux x86_64に対応する。失敗を無視しない。
   所有者の許可がある場合、既存のSwiftUI確認ブランチでは送信するコミットすべてで化合物組成と実測データの有無を確認したローカル記録を利用できる。対象のリポジトリ・ref・旧新コミットと確認結果を記録するJSONをcheckoutの外に置き、`MDS_SWIFTUI_PUSH_REVIEW`で指定する。対象は通常のテキストのソース・workflow・文書の変更に限る。
4. 全テスト（実装・テスト・データ・Pythonのhashが不変なら成功記録を再利用）、Ruff、実装・テストのPyright、公開用検査と文書リンクを確認する。CIのusage limit時もローカル検査を完了し、CI成功とは報告しない。Gitのhookは利用者が回避できるため、所有者のレビューとサーバー側保護を併用する。
5. 実ユーザー名・端末名・私的パス、未公開測定値、研究Procedure、セッション、鍵、token、キャッシュ、DB原本、環境、未確認画像を含めない。合成fixtureだけを明示許可する。画像の変更時はプライバシーを確認する。
6. 著作権表示・ライセンスとバイナリに対応するソースを保持し、LGPLの差替え・再ビルドの権利を妨げない。COD/MPはMITと別条件。MP再作成時は元licenseを全件確認し、BY-NC・不明・GNoMEを除外する。
7. README、導入・DB・ソース案内、対応マニュアル、Release説明を日英で揃える。利用者向けは作業順で整理し、開発情報はこの文書群へ分ける。
8. 正しいtag、ソースとの一致、Setup、告知・対応ソース、DB、fullパッケージ、feed、hashをdraftで検証してから配布する。掲載済みassetとtagは上書きせず、次の版を増加させる。Apple Silicon用DMGも同じタグのCIでビルドする。Developer ID署名・Appleの公証なしと日英で明記し、配布前にマウントした中身を監査する。対応ソース内の上流テスト用画像やアーカイブを読み取れない場合は、上流アーカイブのSHA-256を照合した上でそのファイルをバイナリとテキストとして検査する。アプリの画像には従来どおり画像と出所の検査を行う。
9. Velopackのpackage id、channel、x64を維持し、full更新を常に用意する。v0.15.0で起動時確認と確認後の取得・適用が明示許可された。無効化設定を守り、起動時の自動適用は無効のままにする。PATを埋め込まない。通常のsource pushでは不要な配布バイナリをActionsへ置かない。
10. 最新ReleaseのAssetsには現行版のファイルを掲載する。旧版のMDSソース・対応ソースは現行版名のSourceArchiveにまとめ、元ZIPとアップロード後のハッシュを照合してから旧Releaseの掲載を終了する。稼働中の更新フィードの参照先と対応ソースを保持する。
11. public化前にMP現行規約の確認・署名方針・GitHub保護・再監査を終える。根拠なくreadinessを完了にしない。可視性の変更には別の明示指示が必要。
12. 各Releaseの前に、完了した依存関係スキャンを確認し、lockと実配布物の版に照合する。初回解析の完了前に空の応答が返っても安全確認済みと扱わない。影響する依存は修正し、告知・対応ソースを更新する。版情報だけでなく実装・証明書も検証し、版を上げて再ビルドする。見かけ上の完了のために警告を終了しない。
13. 「実装して」「pushして」は通常、開発ブランチへの保存またはPR作成までとし、Release公開の許可と解釈しない。「正式配布して」「Releasesを更新して」の明示指示後に公開する。公開用mainはPRと、最新baseに対するGitHub Actionsの `test (3.12)`・`test (3.14)` 成功を必須とする。直接push・保護の回避は認めない。個人開発のため他者のレビュー承認は必須にしない。CIの利用制限時もローカル検査を行うが、PRは未マージで保持し、CI必須条件を緩めない。開発中は安定版Release・更新feedを維持する。正式配布前には配布対象ソースのCI成功を確認し、GitHub ActionsでWindows版をビルドしてdraft配布物を検証する。


    PRでは公開・機密情報・安全性の検査を行う。Windows 3.12では変更内容に応じた回帰テストを実行し、
    Windows 3.14とLinuxでは安全性と互換性を確認する。macOSではCocoa起動とOS固有の操作を確認する。
    Windows 3.12での全件テストとカバレッジ80%の検査は手動で実行できる。定期CIは縮小した構成を使う。
    描画処理を変更した場合はWindows 3.12で画像比較を行う。大容量セッションのメモリ確保の検査は画像比較とは別に実行できる。

    mainへのマージ後は軽量な公開用検査を行う。正式配布ではタグとPRのツリーを照合し、両方のWindows CIが
    成功した証跡があれば再検証の範囲を絞る。有効な証跡がなければタグ上で基本動作と代表的な科学計算を検証する。
    タグの検査が成功してから公式パッケージを並列に作成し、完成品と更新フィードを検証する。
