# Linux and macOS builds

[日本語](cross_platform.md)

MDS builds as a Linux x86_64 folder in a tar.gz archive and as an Apple Silicon
macOS app in a DMG. Both builds provide the usual analysis workspaces, Graph
Editor, sessions and exports, including Rust acceleration for XRD and large numeric files. Python Procedure execution uses Windows isolation
and is available on Windows.

## Build and install

Install Rustup and the native C linker first (Xcode Command Line Tools on macOS,
or your C compiler toolchain on Linux).

```sh
rustup toolchain install 1.95.0 --profile minimal
uv sync --frozen --extra dev
uv run --no-sync python scripts/build_desktop.py
```

The build compiles and bundles the Rust shared library for the target OS. Source
installs can use the Python implementations without a compiled library.
The build uses Qt 6.11.2 or newer, checks the matching source archives against
their SHA-256 hashes, collects license notices and runs smoke tests before
packaging on Linux. On macOS it verifies the mounted DMG and exercises the frozen Graph Editor through Cocoa. The resulting
archive and its checksum are in `release_assets/`.

- On Linux, extract the archive, keep its contents together and run
  `./MaterialsDataStudio`. For desktop launchers and document associations, run
  `./MaterialsDataStudio --register-file-types` or use Preferences.
- On macOS, open the DMG and copy **Materials Data Studio.app** to Applications.
  Finder can open session and graph documents. The official DMG is delivered
  without Developer ID signing or Apple notarization. See the [installation
  instructions](installation.md#macos-apple-silicon) for first launch and upgrades.

## GitHub Actions builds

Native CI (`ci-native.yml`) runs Linux compatibility tests and Cocoa desktop checks on pull requests. The full Linux suite runs for changes with wider impact and on schedule. For a full suite on any of the three platforms, run
Native CI manually with `platform=linux`, `macos`, or `windows`.

Run **Native desktop packages** (`desktop-packages.yml`) with `platform=linux`
or `platform=macos` to download a development build and checksum from the run's
Artifacts. Linux uses Ubuntu 22.04 for ABI compatibility. macOS uses an Apple
Silicon runner. Use [Desktop release](maintainers/releases.md) to publish
selected native packages and matching source archives to Releases.

The version-tagged release workflow includes the Apple Silicon DMG and mounts
it for smoke tests and private audit. Local builds may still supply their own
signing identity and notarytool profile through the build script.

[Detailed Japanese build guide](cross_platform.md) ·
[Licenses and corresponding source](building_and_licenses.md) ·
[Publication rules](maintainers/publication_policy.md)
