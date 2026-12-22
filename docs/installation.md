# Install, upgrade and verify

[日本語](installation_ja.md) | [Documentation](index.md)

## Requirements

Windows 11 x64 or Windows 10 x64. The installer is per user; Python, a Python
environment, Igor Pro and .NET do not need to be installed to run MDS. Sending
files to Igor requires your own licensed Igor installation.

## Installation and upgrades

1. Download `MaterialsDataStudio-v<version>-Setup.exe` from the [latest release](https://github.com/tanabe0719/MaterialsDataStudio-public/releases/latest).
2. Save sessions and close MDS. Run Setup, then launch MDS from the Start menu.
3. For later versions, run the newer Setup. Installer-managed installations are
   upgraded with the same package identity. Settings, saved sessions and optional
   reference databases remain separate from application files.

The current installer is unsigned. Verify its hash against
`release-manifest.json`; a hash alone is not a verified publisher signature. Do not treat a
Windows security prompt as proof of identity. Older portable ZIP folders are not
removed by Setup. Save your work before switching between installations.

## macOS (Apple Silicon)

Use macOS 15 or later on an Apple Silicon Mac. Releases that include a Mac
build list `MaterialsDataStudio-v<version>-macos-arm64.dmg`.

1. Download the DMG and `release-manifest.json` from the [release page](https://github.com/tanabe0719/MaterialsDataStudio-public/releases/latest). Run `shasum -a 256` followed by the path to the DMG and compare the result with its entry in `release-manifest.json`.
2. Open the DMG and copy **Materials Data Studio.app** to **Applications**.
3. Try opening the copied app. The Mac build has no Developer ID signature or Apple notarization. If macOS blocks it because it cannot verify the developer, follow Apple's per-app **System Settings → Privacy & Security → Open Anyway** instructions after confirming the source and checksum. Managed Macs may restrict this option. [Apple Support](https://support.apple.com/en-us/102445)

For v0.18.3 or earlier, make the first upgrade by replacing the app in
**Applications** with the copy from a newer DMG. Use a writable folder such as
**Applications** or **~/Applications** for in-app updates.

## Starting MDS

The default Welcome Screen opens either workspace and lists recent documents.
On macOS choose **Settings… → General → On Startup**. Use **File → Workspaces** to return to Welcome.
On Windows and Linux use **On startup** on Welcome or **Preferences → Startup** to choose Welcome,
direct startup, the last active workspace, or restoration of the previous workspace
windows and saved documents. Recovery Center handles interrupted work separately.

Open `.mdss` in Materials Analysis and `.mdsg`, `.pxp` or `.h5xp` in Graph Editor.
Select Igor files from Welcome or supply their paths at launch. MDS keeps their
existing default file associations.

```powershell
MaterialsDataStudio.exe --welcome
MaterialsDataStudio.exe --analysis
MaterialsDataStudio.exe --graph
MaterialsDataStudio.exe --graph "Figure.mdsg"
```

Use the same flags with `python -m materials_data_studio` from a source installation.
Document format takes priority over the workspace flag. On Windows, right-click
the installed MDS taskbar icon to open Materials Analysis, Graph Editor or Welcome.
A running MDS can open or activate the requested workspace. Use `--new-instance`
to intentionally launch a separate process.

## Pick the right asset

| Asset | Purpose |
|---|---|
| `...Setup.exe` | Install or manually upgrade MDS |
| `...macos-arm64.dmg` | Install or manually upgrade on Apple Silicon |
| `COD-....zip` | Optional COD reference database |
| MP database | Not distributed; use only a lawfully obtained local index |
| `...Manuals.zip` | Optional standalone offline HTML manuals, English and Japanese |
| `...ApplicationSource.zip` / `...CorrespondingSources.zip` | MDS source and third-party corresponding source |
| `release-manifest.json` | SHA-256 checksums for release assets |
| `...full.nupkg` / `releases.win.json` | Maintainer/updater files; do not run them as installers |

For example, `Get-FileHash -Algorithm SHA256 .\MaterialsDataStudio-v0.18.4-Setup.exe`.
Compare the result with the matching asset’s `sha256` field in `release-manifest.json`.

## In-app updates

On macOS, open **Materials Data Studio → Settings… → General → Software Update**.
You can also choose **Check for Updates…** from the application menu.
On Mac, choose **Settings → General → Software Update**. Select `tanabe0719` to check for a newer official stable release or `pawawa-pururun` to choose from the fork’s available versions, including development builds. Save your documents before installing. Older versions may not open newer files.

In Finder, select an `.xy`, `.ras` or `.rasx` file and choose **Open With → Materials Data Studio**. Measurements are added to XRD without replacing the current session or graph. For multicolumn text, confirm the angle and intensity columns. To change the default app for a format, use **Get Info → Open with → Change All**.

Choose **Download Update** to download and verify the package. Save all open
documents and close any other copies of the app. Choose **Install and Restart…**
and confirm to finish. If your copy has no Software Update section, install the
new DMG manually once.

On installed Windows copies, MDS checks for updates at startup and shows release notes when a newer version is available. Choose **Download update**, then **Restart and update**; unsaved sessions and graphs are confirmed before applying. **Later** leaves the current version running. Disable automatic checks using **Do not check for updates at startup**, and restore them through **Help → Check for updates at startup**. **Help → Check for updates…** always remains available in both the main window and Graph Editor. Downloads and installation require confirmation; startup never silently applies a downloaded package.

Versions before 0.15.0 do not have this feature: install the latest version once with Setup. Source/portable copies also use Setup. Settings, saved files and reference databases are retained; MDS does not send measurement data when checking for updates.
[Install optional databases](reference_databases.md).
