# Workspace lifecycle and verification / ワークスペースの起動・終了と検証

## Design

The previous startup code owned document windows in two separate paths.
Materials Analysis retained the Graph Editors it opened and closed them with
the analysis window. `WorkspaceController` now owns the three top-level window
types and routes opens, switches and restore requests on the Qt GUI thread.
Each analysis session and graph document retains its own undo stack, dirty
state, jobs and recovery snapshots. Legacy PXP views saved *inside* an MDSS
continue to follow that analysis session.

- `bootstrap.py` handles the update worker and Velopack hooks before GUI startup.
  `startup_routing.py` classifies command line requests. Explicit document
  requests take priority over workspace flags and saved preferences.
- `document_open.py` continues to use a same-user local endpoint. Version 2
  adds narrowly typed workspace and document requests. The controller queues
  requests during nested Qt import loops. The explicit new-instance flag
  skips forwarding. The document-forwarding preference remains available.
- `workspace_controller.py` constructs each workspace on demand. It records
  recent activation and the open window set for normal restoration. Current
  documents are deduplicated by path. It waits for a successful open before
  closing Welcome. Auxiliary windows do not keep the application running.
- `recent_documents.py` migrates existing file history to a shared local list.
  File timestamps are recorded on successful opens or saves. List rendering
  does not contact external drives. Missing paths are handled on open.
- `workspace_transfer.py` validates a complete graph revision before committing
  it as one Undo operation. It allocates independent names and wave identities.
  Source paths and notes from extra data columns are excluded. PPMS uncertainty
  is carried over when corresponding error data are available.
- `windows_jump_list.py` registers tasks using Windows Shell COM and reuses the
  current process AppUserModelID if set by Velopack. Tasks use the stable
  root executable when available, preserving the installer identity and
  avoiding a versioned directory in the task target.
- Update and OS shutdown use each window's save confirmation. Window-close
  validation covers only the window being closed. Update application still
  requires consent, idle workspaces and no other running instance. Normal
  restoration can reopen saved paths or an empty workspace. Recovery copies
  remain separately discoverable by Recovery Center.

## Verification

Run the workspace and transfer tests, then the repository's full publication
validation. Start the synthetic benchmark with
`python scripts/benchmark_startup.py --repeat 3 --extended` in a checkout with
the pinned environment. The benchmark measures fresh Python processes with the
current OS cache state. The report separates default Welcome, direct analysis,
direct Graph Editor, MDSS/MDSG, transitions from Welcome and combined use.
Review the output in the local workspace. Do not commit user sessions or
machine-specific traces.

Use a clean Windows 11 test account for the following installed checks. Build
candidate binaries in GitHub Actions and keep the stable feed unchanged during
development.

1. Install the candidate from an approved CI artifact. Open the installed
   shortcut, pin its taskbar icon, close MDS and invoke each task. Repeat with
   both workspaces already open. Verify one taskbar group.
2. Open saved synthetic files with Japanese characters and spaces from Explorer.
   Invoke both workspace tasks while a document is being read. Confirm that
   additional requests land in the running process and unsaved work stays open.
3. Test Welcome and Workspace menus in English and Japanese, light and dark,
   at 100%, 150% and 200%. Check keyboard selection, geometry restoration and
   closing both workspaces in each order, including Cancel on unsaved work.
4. With both workspaces open, test an update from an older installed candidate
   against an approved test feed. Verify save cancellation, blocked application
   during a job, document reopening and continued operation of pinned tasks.
5. Open the PXP/H5XP examples through Graph Editor and reopen an exported H5XP
   in a licensed Igor Pro installation. Verify axes, waves and annotations.

## 日本語

従来は起動経路によってウィンドウ管理が分かれ、材料解析から開いたGraph Editorは
材料解析の終了と連動していました。現在は `WorkspaceController` がトップレベル
ウィンドウを管理します。保存確認・Undo/Redo・Worker・自動保存の責務は各文書にあり、
旧MDSS内のPXPビューは材料解析セッションに従います。

起動引数の解析、同一ユーザーのローカルIPC、通常の復元、復旧コピーは別々に扱います。
Welcomeは解析UIを遅延し、各作業画面を開く時点で必要なUIを読み込みます。
Windowsタスクバーは既存のAppUserModelIDとVelopackの安定した起動パスを利用します。
転送時はWave名を割り当て、転送先を全体検証したうえでUndoを1件追加します。

Windows 11の導入版では、タスクバーへピン留めした各タスク、Explorerからの起動、
日英とLight/Darkおよび表示倍率、両作業画面を開いた状態での更新を上記の手順で確認します。
研究データの代わりに合成文書を使用します。正式配布用ビルドと同じGitHub Actionsを利用し、
検証中の更新先には専用のテストフィードを使います。

## Unreleased / 未配布

- Independent Materials Analysis and Graph Editor, Welcome Screen and shared
  recent documents, direct launch flags, and Windows taskbar tasks.
- Independent close/recovery and undoable transfer between workspaces.

- 材料解析とGraph Editorの独立管理、ウェルカム画面、共通の最近使った文書、
  起動引数とWindowsタスクバーのタスクを追加。
- 画面を個別に閉じて復旧でき、ワークスペース間でUndo可能な転送に対応。

## Workspace UI conventions

- Use the semantic palette in [theme.py](../../src/materials_data_studio/ui/theme.py)
  for surfaces, text, selection and feedback. Resolve the system preference at
  runtime. Keep interactive plot appearance and scientific figure styles in the
  plotting layer.
- Reuse [action_layout.py](../../src/materials_data_studio/ui/action_layout.py)
  for action grouping, primary/destructive/stop roles and feedback. Use
  [panels.py](../../src/materials_data_studio/ui/panels.py) for collapsible
  settings, explicit target scopes and bilingual search matching.
- Match search terms against labels and stable keys. A search result in Graph
  Editor routes to an existing control without writing settings or changing the
  selected object. In the Experiment Tree, preserve ancestors and restore the
  user's expansion state on clear.
- Use display headers for tables and keep stable field keys for persisted data
  and exports. Keep unrounded numeric values and let long content be inspected
  without forcing the work area to grow.
- Use the application background for both workspace sidebars. Keep their navigation
  lists free of enclosing frames, reserve the surface color for form controls, and
  place section rules outside heading text. Use shared line icons with accessible
  names for dataset actions and the experiment hierarchy.
- Capture synthetic views using [capture_ui_review.py](../../scripts/capture_ui_review.py).
  Compare the same fixtures before and after a change. Check both appearance
  modes, long labels, a smaller window and a representative high DPI scale.

### Layout and visual review checklist

- Keep the teal accent from the shared theme. Use window background behind work areas,
  panel surfaces for inspectors, native canvas styles for figures, and muted surfaces for
  selected supporting regions. Use separators around form sections. Reserve complete borders
  for controls, tables and independent panels.
- Use shared controls, compact_forms, button_role and the icon providers in icons.py.
  Group data actions apart from Close. Prefer a single primary action per group.
  Icon-only actions need an accessible name, tooltip and keyboard or menu route.
- Use dynamic form wrapping and scroll areas. At narrow widths, keep the complete field
  or section available on a scroll or overflow path. Keep names, units, uncertainty, and
  refinement controls readable. Preserve library or selection tables and their existing
  semantics when styling numerical result tables.
- Set density through appearance/interface_density. Adjust controls and spacing while
  retaining the font scale. The interactive plot override applies to interactive
  PyQtGraph scenes. Graph Editor document style and exported figures use their own settings.
- Capture the affected workflows before and after using the same synthetic inputs.
  Check Light/Dark, English/Japanese, a narrower viewport and HiDPI. Include empty, running
  and populated states where applicable. Compare with the approved reference, fix the differences
  that affect legibility or use, and capture again. Review privacy and hashes for public images.
- Compare startup and relevant editing paths with benchmark_startup.py or the corresponding
  feature benchmark. Keep paint and resize handlers free of dataset traversal and scientific
  recalculations, apart from render work already required to draw the plot.
- Save compatibility and performance evidence separately from user instructions. Keep
  public screenshots reproducible from shipped demo data or visibly synthetic fixtures.

## SwiftUI workspace

All Apple Silicon bundles use SwiftUI and AppKit. The private executable runs
`macos_worker.py` over stdio. Shared workflows produce the plot specifications,
exports and document revisions without creating a window or loading Qt.
The mounted bundle must pass the native launcher and component checks.
The in-app updater uses the same checks and offers only releases marked
`<!-- mds-macos-native-v1 -->` from the installed app's repository.

A single SwiftUI horizontal split sizes the sidebar, canvas and inspector together.
The sidebar list owns row selection and keeps its filter above the scrolling content.
macOS supplies the window materials and accent colors. The scientific preview is
opaque and zoom uses a system control
group. Follow the [BAMA macOS design skill](https://github.com/daveebbelaar/bama)
and [Apple Design skill](https://github.com/dickwu/apple-design-skill) when reviewing
toolbar placement, interaction states, and visual hierarchy. Additional references
[Sketch Copenhagen](https://www.sketch.com/blog/a-tour-of-copenhagen/),
[Sketch on Refero Styles](https://styles.refero.design/style/4caadb3c-3865-4a4d-9e1a-46478ac71078),
and [Apple's macOS design updates](https://developer.apple.com/videos/play/wwdc2026/289/).

Run `uv run python -m scripts.check_macos_workspace` on Apple Silicon with
Xcode 26 or later to build and capture populated SwiftUI workspaces. The focused
workflow uses the macOS 27 runner and retains only PNGs generated from repository
demo data. Each PNG needs review before inclusion in the public manuals.
