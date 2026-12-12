# Publication workflow / 公開用の作業規則

These instructions apply to this tree and its publication checkout.
この作業ツリーと公開用checkoutに適用する。

- The default publication destination is `tanabe0719/MaterialsDataStudio-public`.
  Keep it **private** until the user explicitly requests a visibility change.
  Never change visibility as part of a normal push or release.
- If `.publication-root` is absent, this is the development tree with private
  history. Export using `python scripts/export_publication.py`; commit and push
  **only from `.publication/MaterialsDataStudio`**, never by adding a public
  remote to the development tree. Do not mirror or push the old history/tags.
- If `.publication-root` exists, work directly in the clean publication tree.
  Read `docs/maintainers/publication_policy.md` before any push/release.
- Install `.githooks` using `git config core.hooksPath .githooks`. Do not bypass
  hooks, use force/mirror/all pushes, or overwrite published version tags/assets.
- Run `python -m scripts.validate_publication`, then
  `python scripts/publication_check.py --secrets` before pushing. Reuse a valid
  validation result only while its content fingerprint still matches.
- Keep README, installation guides, application/Graph Editor manuals and
  release notes in English and Japanese. Keep engineering details outside user
  manuals. Do not copy private development reports or raw GUI audit evidence.
- In every formal release PR, update the displayed version and highlights in
  both READMEs together with the app version and the bilingual release notes.
- Ship the MDS license, exact dependency notices, corresponding source, full
  update package/feed, checksums and optional DB attribution with release binaries.
  Run the release verifier before publishing. Never embed GitHub/API credentials.
- Keep the existing Velopack package id/channel, increase future release versions,
  and preserve source access while its binaries remain offered. Acquisition of
  online updates was explicitly authorized for v0.15.0. Respect startup opt-out;
  require consent for downloads and applying updates; never silently auto-apply.
- Ordinary main merges run lightweight publication checks. PRs require Python
  3.12 and 3.14 checks against the up-to-date base. Keep publication and safety
  checks in every profile. Use focused tests for classified changes and full
  tests for uncertain changes. On releases, use the focused tagged suite only
  when successful PR checks cover the exact release tree. Otherwise run full CI.
  Build the Windows installer, Linux archive when selected, and Apple Silicon
  DMG in parallel after the tagged checks. Disclose the Mac signing policy and
  audit the mounted DMG. A failed CI gate postpones distribution.
  Use GitHub-hosted runners in the approved distribution repository. Upload only
  the verified build inputs and required audit evidence. Verify the original
  Actions artifact and run local privacy checks before creating a draft.
- GitHub CI quota failures do not justify skipping local checks. Record local
  successful checks and report the CI account limitation without changing billing.
- Requests to implement changes or push do not authorize publishing a Release.
  Normally save changes on a development branch or open a pull request. Publish
  only after an explicit instruction to formally distribute or update Releases.
- Public `main` accepts changes only through a pull request with successful CI
  checks for Python 3.12 and 3.14 against the up-to-date base. No direct pushes or
  protection bypasses; a CI quota failure leaves the PR unmerged.

「実装して」「pushして」だけではReleaseを公開せず、通常は開発ブランチへの保存・PR作成までとする。
「正式配布して」「Releasesを更新して」の明示指示があって初めて公開する。
公開用mainはPRと最新baseに対するPython 3.12・3.14のCI成功を必須とし、直接push・保護の回避は禁止。
通常のmainマージ後は軽量な公開用検査を行う。PRでは変更範囲に応じた検査を行い、不明な変更は全件を実行する。
安全性・機密情報の検査は各プロファイルで維持する。正式配布時はタグとPRの検証済みツリーを照合し、一致を証明できなければ全件検査に戻す。
タグの検査成功後、Windows・macOSと選択したLinuxの成果物を並列でビルドする。macOSの署名・公証方針を日英で明記し、DMGの中身を監査する。
承認済みの配布リポジトリのGitHubホストランナーを使い、検証済みのビルド成果物と必要な証跡だけをアップロードする。
ドラフト作成前にActionsの元ZIPを照合し、ローカル機密検査を実施する。
正式配布のPRでは、アプリの版と日英リリースノートにあわせ、日英READMEの現行版と主な変更点も更新する。
CIの利用制限時も必須条件を緩めず、PRを未マージのまま保持する。

既存履歴の公開用remoteへのpushは禁止。研究データ、個人パス、鍵、ローカルDB、監査原文を含めない。
公開可否の未確認事項は `packaging/publication.json` に保持し、解決していない項目を完了扱いしない。

# UI design / UI設計

- Follow the UI conventions and visual review checklist in
  [Workspace lifecycle](docs/maintainers/workspace_lifecycle.md) when changing the interface.
  Keep the shared palette, icon treatment, control states and layout hierarchy consistent.
- UI changes affecting workflows or layout need actual application screenshots with synthetic data,
  relevant bilingual manual updates, and performance checks for the affected interaction.
- UIを変更する場合は共通の配色・アイコン・操作部品を利用し、設計ガイドの画面比較手順に従う。
  合成データで撮影し、影響範囲に応じて日英マニュアルと性能を確認する。
