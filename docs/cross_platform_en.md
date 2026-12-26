# Linux and macOS builds

[日本語](cross_platform.md)

MDS builds as a Linux x86_64 folder in a tar.gz archive and as an Apple Silicon
macOS app in a DMG. Both builds provide the usual analysis workspaces, Graph
Editor, sessions and exports, including Rust acceleration for XRD and large numeric files. Python Procedure execution uses Windows isolation
and is available on Windows.

## Build and install

Install Rustup and the native C linker first (Xcode 26 or later on macOS,
or your C compiler toolchain on Linux).

```sh
rustup toolchain install 1.95.0 --profile minimal
uv sync --frozen --extra dev
uv run --no-sync python scripts/build_desktop.py
```

The build compiles and bundles the Rust shared library for the target OS. Source
installs can use the Python implementations without a compiled library.
All platforms use Qt 6.11.2 or newer. On macOS, SwiftUI and AppKit handle
interaction. The bundled Python worker uses the same PyQtGraph plots as
Windows and renders them offscreen. Normal builds include PySide6, shiboken6
and pyqtgraph. Graph Editor and figure export share Matplotlib on both systems.
If an older version rejects updates containing Qt, install from the new DMG manually.

The build verifies the upstream sources and gathers license notices. The Mac
build checks the mounted DMG for Qt components and renders both workspaces
with the bundled worker. The archive and its checksum are in `release_assets/`.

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

## SwiftUI workspace on Apple Silicon

Use ⌘K to search for actions and ⇧⌘K for Graph Commands. Drop documents to open them or measurement files to import data on the home screen or in a workspace. Pin frequently used documents in Recents.

Choose **Send to Graph Editor** to start a document in a new window or add a graph, traces or waves to an open document. Check the axes and units before appending traces. Units are preserved without conversion. Undo removes the entire addition in one step.

Search the XRD inspector for settings, background processing and actions for all datasets. Preview CIF changes by simulation. In Analysis Workbench, edit recipe steps individually or import and export JSON.

The standard Mac build opens the native workspace. The optional `--swiftui`
argument adds a review label to the DMG filename. In the Welcome window, choose
**Materials Analysis** or **Graph Editor** under **Start a Workspace**. Select a recent
document or use **Open Document** to browse for a file. Both
workspaces keep the source list on the left, the figure or data table in the
center, and editing controls in the Inspector. Filter the source list using its
search field. Drag the pane boundaries to resize them. Use the toolbar or
the View menu to show and hide the sidebar and Inspector.

On an analysis plot, left-drag to pan, right-drag to zoom into a rectangle, or use the wheel
or a pinch gesture. Right-click to enter **Axis limits** or choose **View All** to reset.
Use **Dataset style** to edit the selected curve’s line, markers and legend text.
Residuals with the same horizontal coordinate appear below the main plot and zoom with it.
In XRD Peak Fitting, **Fit log** reports Rwp and changes for each Le Bail cycle.

Import synthetic or measured XRD, MPMS and PPMS data in Materials Analysis.
Use the toolbar to save an MDSS session, export the figure, or transfer the
active plot into Graph Editor. Edit axes and trace appearance in the Inspector,
perform a Quick Fit, or select a wave or table to edit its cells. Use **Graph Commands** for the shared scientific command engine. Save an
MDSG document to open it in the existing desktop application. In XRD, choose
**Phase Search–Match**, select an experimental dataset and radiation, then
detect peaks. Select the peaks to match and specify the reference source and
filters. Review ranked phases on the diffraction preview and add calculated
patterns or markers to the analysis. In **Peak Fitting**, select the measured
dataset and CIF phase, apply the arPLS background, and set the fit range and
refinement parameters. Compare the observed pattern, fit and residual, then
export the figure or results. Use **Databases** in Phase Search–Match to register
and verify COD Inorganic and Materials Project indices. Import a CIF or select **Edit CIF Structure** for
a simulated phase to edit its unit cell, atom sites, and simulation parameters.
Use **Save Edited CIF As** to write a separate structure file.

In MPMS, set sample information and units and run a Curie–Weiss fit. The PPMS
Inspector contains low-temperature heat capacity, Debye–Einstein, residual
entropy, and transport fitting controls. For custom plots, create calculated
columns, select axes, and fit an expression. Use the Inspector to switch
between the data plot and available residuals.
The **More** menu opens the molecular weight calculator, Shannon radii, and
the RASX converter. Select multiple RASX files to export them as XY or DAT.
Open **Analysis Workbench** from the same menu to compare and export results,
preview and apply recipes, link registered samples, and inspect processing history.
Use **Recovery Center** to open a retained session or graph as an unsaved copy.
Choose **Materials Data Studio → Settings** (⌘,) to set the appearance, control
density, startup workspace, and Igor Pro location. The plot tabs control the
analysis preview's labels, ticks, typography, and colors. **Export Analysis Plot**
uses the same appearance and accepts dimensions, resolution, or a selection of
curves, depending on the format. Choose **Restore Previous Workspace** to open the
last active saved document on startup, or use Recovery Center for autosaved work.
In Graph Editor, use **Add to Graph Document → Load Waves** to preview text
columns and choose wave names and number/text types, or load an ITX file
directly. In the Inspector, **Edit Graph** adds traces, images, and annotations,
shows or hides the legend, or resets the axes to fit the data. **Export Graph**
can save figures with the graph's original or custom
size and write selected traces and images as CSV or TSV. Use **Send to Igor Pro**
to create and open an editable experiment.

The SwiftUI build uses the existing Python session and graph codecs,
analysis routines and figure exports. Apple Silicon with macOS 15 or later is
the build target. The zoom controls use Liquid Glass from macOS 26 onward.

### Comparing datasets and refining XRD series on Mac

On Mac, Control-click a dataset to duplicate it, remove it, or edit its name and tags.
Open **Data and Branches…** in the Inspector to inspect raw and processed values.
For MPMS and PPMS branches, row numbers refer to the full measurement, start at zero and include both endpoints.
Choose a signal and click **Preview** before **Apply branches**. Applying an automatic split replaces existing branches.
Refit branches after changing their range or mode. In Custom Plot, choose **Edit columns** to duplicate or delete columns.
Click **Save edits** before moving to another page. The original measurement values remain available.

For XRD, click **Estimate arPLS Background** to preview the curve, then enable **Subtract background**.
For a simulated CIF phase, adjust particle size, isotropic strain and preferred orientation.
Check the active session before applying wavelength or normalization to all patterns.

In Materials Analysis, use the menu beside XRD, MPMS and PPMS to show or hide
all datasets in the current measurement view or apply a color palette. Control-click
a dataset to move it up or down. In Graph Editor, select a trace in the Inspector,
choose its color and opacity, then click **Apply**.

1. Import the measured XRD patterns and a CIF. Open **Sequential Le Bail** in the toolbar.
2. Choose a phase, radiation and preset. Enable the patterns in the desired order.
   Enter each condition and press Return. For reference-centered refinement, choose
   **Set Reference** in the row menu.
3. Enter both 2θ limits or choose **Use measured limits**, then click **Run**.
   Pause takes effect after the current pattern. Review Rwp and warnings and use
   **Show Fit** to inspect the observed, calculated and residual curves.
4. Use **Export CSV** to save the summary. **Graph Editor…** creates an editable
   trend or diffraction map. Enter HKL groups such as `1 1 0; 2 0 0` to overlay
   reflections. Turn off acquisition order to use measured conditions.
5. Choose **Done** and save the analysis session to keep the sequence and fits.

#### Refinement settings and fit review

In **Sequential Le Bail**, open **Sequence Actions → Edit Strategy** to set
parameter bounds, initial values, background, stage order and quality thresholds.
Use **Preflight Check** before a run to check the selected patterns and CIF.
A check does not replace a fit. Use the menu on a row to assign a branch and
segment, then choose **Sequence Actions → Phase Segments** to set a different
CIF and strategy for that segment. A pattern override takes precedence over
its segment. **Clear Overrides** restores inheritance.

In **Peak Fitting**, choose **Use as Sequential Template** and select the
current or fitted parameters. To revise one pattern, choose **Open in Peak
Fitting** on its row and use **Apply to Sequence** to return the fit. **Done**
returns without applying the changes. Review the fit log before accepting a
result. Accepted results can be exported as fitted CIFs. **Export Detailed
Fits** writes the fit data and companion files to the selected folder.

In **Shannon Radii**, use **Color by** to compare atomic radius, covalent radius
or Pauling electronegativity. Gray indicates missing data. Select an element
to see the available ionic radii by coordination and oxidation state.

### Adding multiple files on Mac

Select the target analysis module and use the toolbar’s + button, or choose Load Waves
from the Graph Editor’s + menu. Select multiple files in the dialog or drag files
from Finder onto either workspace. Review column mappings and CIF settings for each
file as needed. Cancel skips that file. Any read failures are listed at the end.

### Graph formatting and app versions

Select a graph and choose a target under Detailed Formatting in the right sidebar.
Search for settings, expand a section, edit the values and press Apply. Use Also apply
to axes to share just the changed settings with other axes. Undo reverses one application.

On Mac, choose **Settings → General → Software Update**. Select `tanabe0719` to check for a newer official stable release or `pawawa-pururun` to choose from the fork’s available versions, including development builds. Save your documents before installing. Older versions may not open newer files. For manual installation, save the verified DMG and open it in Finder.
