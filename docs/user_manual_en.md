# Materials Data Studio User Manual

File open, save, and folder pickers start in the last folder selected anywhere in the app. This folder is remembered after a restart. Cancelling a picker leaves the remembered folder unchanged.

[English](user_manual_en.md) | [日本語](user_manual.md) · [Documentation / 文書一覧](index.md)

**Applies to:** v0.18.7

On Windows and Linux, click a section title to expand or collapse its settings. On Windows, this release fixes missing RAS and RASX icons when MDS is the default app.

**Updated:** 2026-12-23

Materials Data Studio is a desktop application for importing, comparing,
processing, fitting, and exporting laboratory XRD, MPMS, and PPMS data. This
manual follows the implemented application and its calculation paths. Every
file shown in the screenshots is anonymous synthetic demonstration data made
specifically for the manual.

This is the main analysis guide. The independent Graph Viewer has its own detailed
English/Japanese manuals and Python / mds Help in its **Help** menu; see Section 8.4
for a feature overview and how to open it.
See the [dedicated Graph Editor manual](graph_viewer_manual_en.md) for wave preparation/calculation,
graphs and images, formatting/annotations, analysis, saving and Igor transfer.
Reduce dimensions or DPI if a figure export is too large.

> **Scientific-use notice**
>
> The application assists analysis; it does not establish phase identity or
> validate a physical model. Always verify units, composition, sample mass,
> measurement conditions, fit ranges, and residuals, and retain the original
> data together with the analysis settings.

## Contents

- [1. Starting and Closing](#section-1)
- [2. Main Window](#section-2)
- [3. XRD](#section-3)
- [4. MPMS](#section-4)
- [5. PPMS Heat Capacity](#section-5)
- [6. PPMS Electrical Resistivity](#section-6)
- [7. PPMS Custom Plot](#section-7)
- [8. Tools](#section-8)
- [9. Sessions](#section-9)
- [10. In-application User Manuals](#section-10)
- [11. Output](#section-11)
- [12. Troubleshooting](#section-12)
- [13. Input Files and Units](#section-13)
- [14. Reproducibility Checklist](#section-14)
- [15. Shared Analysis Workflows](#section-15)

In Graph Editor, Data organizes waves, Analysis provides fitting/signal processing, and Statistics provides reports and tests.

PPMS Resistivity fit curves/residuals and Heat Capacity low-temperature fit curves are displayed only within the saved fit temperature interval.
Editing range controls alone does not change a previous fit's extent; run the fit again to use new bounds.
In Custom Plot, right-click a dataset filename and select **Manually configure branches…** to define named inclusive, zero-based row intervals while inspecting the raw table and preview.
Choose **Apply** to commit, then select child branches to configure their styles and fits. **Cancel** leaves definitions unchanged.
Original file data is retained and branch definitions are stored in the session.

## Working with v0.18.7

- Graph Editor includes 27 built-in figure templates. Choose **Graph → Create Graph from Template…**, assign columns or waves, and check units and row ranges before plotting.
- Save a graph or layout as a reusable figure template, or apply just the fonts, lines, markers and axes with **Graph Style Templates**. Review fixed axis limits and sample names in annotations when changing datasets.
- Apple Silicon Macs now use a SwiftUI workspace for analysis, graph editing and document recovery. Install this version from the DMG. Finder can open XY, RAS and RASX directly in XRD. Choose the official stable channel or the fork in Software Update.
- Windows and Linux use MDS blue for primary actions and gray for hover and selection. Windows Explorer uses distinct icons for .mdss, .mdsg, .xy, .ras and .rasx when MDS is selected as the default app.


- Click the eye next to a dataset to hide it. Click the crossed-out eye to show it again. The gray row identifies the editing target. The two eye icons above the list show or hide all datasets.
- In Materials Analysis and the diffraction windows, choose **Rectangle zoom** and drag across a region. Click the button again to return to panning. **Auto range** resets both axes. **Autoscale Y** fits the vertical range to data within the current horizontal interval.
- In XRD, editing **Wavelength** switches the preset to **Custom**. Selecting a preset restores its wavelength. The main and residual plots follow the same horizontal direction when you invert the axis.

- Windows and Linux users can run multiphase Le Bail fits in Peak Fitting and Sequential Le Bail. Use the built-in MDS engine or connect a separately installed GSAS-II or FullProf. Start from a CIF or enter a space group and initial cell.
- Compare previous fits with Restore, review the reason for a flagged pattern and sort Search Match results by column. Export plotted measurements to Igor Text (.itx) or switch the diffraction axis to Q (Å⁻¹).
- Choose MPMS cooling and warming protocols manually when the recorded field history is incomplete. The first warming scan assumes zero-field cooling.
- Windows tries Direct3D 11 for supported interactive plots and falls back to compatible rendering when needed. Use Preferences → Appearance → Rendering Engine to choose Compatibility, then restart.

## 1. Starting and Closing

### Welcome and independent windows

![Welcome with workspace shortcuts, recent files, Preferences and Check for updates](screenshots/100_welcome.png)

Use **Preferences** to set what opens on startup. **Check for updates…**, directly below it, opens the same update check as **Help > Check for updates…** in either workspace.

Use **New Analysis Session** for XRD, MPMS and PPMS or **New Graph Document**
for waves, tables and figure editing. Use **Open files…** for existing documents.
You can also open **Example Data** or drop files onto Welcome.

The recent list shows each filename, document type and when it was last opened.
Double-click a document or select it and press Enter to open it. Hover over its
name to see the full path. Right-click or press Shift+F10 to open the containing
folder, copy the path, pin the entry or remove it from the list. For shared
data formats dropped onto Welcome, choose the destination workspace.

Use **Workspace** at the upper right to activate or create a workspace window,
switch to an open window, or show Welcome. Closing a window asks about its own
unsaved work. Other workspaces stay open. Closing the last workspace or Welcome
window exits MDS. [Starting MDS](installation.md#starting-mds).


### 1.1 Starting the distributed application

Download and run `MaterialsDataStudio-v<version>-Setup.exe` from GitHub Releases.
It installs per user on Windows 10/11 x64. Python and .NET are not required.
Launch **Materials Data Studio** from the Start menu. The accompanying SHA-256 file
can be used to verify the download.

To upgrade, save your work, close MDS and run the newer Setup.exe.
An existing installer-managed installation is upgraded while settings, saved sessions
and external reference databases are retained. Legacy ZIP users should run Setup.exe once to establish an installed copy;
old ZIP folders are not automatically removed.

A new empty session opens on first launch. A normal workflow is:

1. Choose `XRD`, `MPMS`, or `PPMS`. Open independent utilities from `Tools`.
2. Use `File > Import Data` or the import button above the dataset filter.
3. Select an item under `Datasets`, then adjust its controls in the right panel.
4. Analyze the data and save with `Export Data`, `Export Figure`, or
   `Save Session`. Use `File > Send to Igor Pro` to continue editing the current
   plot in Igor Pro.
5. Press F1 for the default English manual. The Japanese manual is available
   separately under `Help`.

The application initially prepares only the XRD workspace. MPMS, PPMS,
Matplotlib, SciPy fitting, and the XRD peak-fitting window are loaded when first
used. The first selection can therefore take a little longer without changing
analysis, session, or Undo/Redo behavior.

Close the main window with its standard close button. If the session has
unsaved changes, choose `Save`, `Discard`, or `Cancel`. After an abnormal exit,
the next launch may offer the latest recovery copy. Save a recovered workspace
under a new name with `Save Session As`.

### Software updates

On macOS, open **Materials Data Studio → Settings… → General → Software Update**.
You can also choose **Check for Updates…** from the application menu.
On Mac, choose **Settings → General → Software Update**. Select `tanabe0719` to check for a newer official stable release or `pawawa-pururun` to choose from the fork’s available versions, including development builds. Save your documents before installing. Older versions may not open newer files.

### Open documents from Finder on Mac

Double-click a graph document (`.mdsg`) or analysis session (`.mdss`, `.mdsession`) to open it, including when starting the app. If another application is the default, right-click the file and choose **Open With → Materials Data Studio**. Inside the app, press **⌘O** to select a document.

In Finder, select an `.xy`, `.ras` or `.rasx` file and choose **Open With → Materials Data Studio**. Measurements are added to XRD without replacing the current session or graph. For multicolumn text, confirm the angle and intensity columns. To change the default app for a format, use **Get Info → Open with → Change All**.

Choose **Download Update** to download and verify the package. Save all open
documents and close any other copies of the app. Choose **Install and Restart…**
and confirm to finish. If your copy has no Software Update section, install the
new DMG manually once.

On installed Windows copies, MDS checks for updates at startup and shows release notes when a newer version is available. Choose **Download update**, then **Restart and update**; unsaved sessions and graphs are confirmed before applying. **Later** leaves the current version running. Disable automatic checks using **Do not check for updates at startup**, and restore them through **Help → Check for updates at startup**. **Help → Check for updates…** always remains available in both the main window and Graph Editor. Downloads and installation require confirmation; startup never silently applies a downloaded package.

Versions before 0.15.0 do not have this feature: install the latest version once with Setup. Source/portable copies also use Setup. Settings, saved files and reference databases are retained; MDS does not send measurement data when checking for updates.

### Linux and macOS builds

On Linux, extract the complete application folder and run `./MaterialsDataStudio`.
Run `./MaterialsDataStudio --register-file-types` or use Preferences → Applications
to register the launcher and document types for your account.
On Apple Silicon, copy the app from the DMG to Applications.
Both platforms support analysis, editing and exports, as well as viewing, editing
and converting Procedure source. Python Procedure execution uses Windows isolation.
See [native build requirements](cross_platform_en.md).
For the SwiftUI build, see [the Mac workspace guide](cross_platform_en.md#swiftui-workspace-on-apple-silicon)
for sequential Le Bail refinement, dataset comparison and Settings (⌘,).

### 1.2 Starting from a development checkout

Install Python 3.12 and `uv`, then run at the repository root:

```powershell
uv sync --extra dev
uv run materials-data-studio
```

## 2. Main Window

### Working on macOS

- Choose **Try demo data** for a synthetic diffraction pattern. Drop a document onto the welcome screen to open it or drop measurements to start an analysis. Right-click a recent entry to reveal it in Finder, remove the entry or clean up missing files. Use **File → Open Recent** while working.
- Use **⌥⌘N** to compare documents in independent windows. Check the Edit menu for the next undo or redo action. Press **⌘K**, search the available commands and use the arrow keys and Return to run one.
- Choose **Plot with results** below a results table or in the peak fit export menu to transfer the plot with an editable note. Single-pattern fits include Rwp and available lattice parameters. Select text results from the save and export menu.
- Stop requests take effect at a checkpoint. Imports already completed are kept. A running CIF calculation or figure render can take time to reach the checkpoint.
- The main analysis preview offers quick PNG, PDF and SVG export. For specific dimensions choose **Publication size** in the export sheet for 8.6 cm, 17.8 cm or 16:9.


![Materials Analysis with a measured XRD pattern and dataset details](screenshots/101_materials_analysis.png)

Below the dataset list, use the information icon for details. The next icons
duplicate, rename, or remove the selection. Expand **Series colors** using the
palette row to apply a color scheme.

The main window contains:

- **Menu bar:** `File`, `Tools`, `View`, and `Help`.
- **Work bar:** document name and save status, Save, Undo, Redo, the analysis module,
  **Analyze**, and the two side-panel controls.
- **Datasets:** eye icons for visibility, the active editing selection, and a
  line/marker sample matching each plotted curve.
- **Interactive plot:** displayed data and analysis results.
- **Right panel:** module, dataset, style, and analysis controls.
- **Status bar:** operation and error summaries.

Dragging dataset rows changes both legend order and gradient color assignment.
Use the dataset context menu for `Duplicate`, `Rename`, and `Remove`. Removal
changes the session, so save first when the dataset may be needed later.

Use **Mode** in the work bar to choose XRD, MPMS or a PPMS workspace. Use the options beside **Interactive plot** to change the plot mode. The legend starts in the upper right. Drag it to reposition it. If you drag it fully out of view, it returns to the nearest position inside the plot. The row immediately below the plot title shows units and other controls for the active MPMS or PPMS plot. **Display and stacking** is in Datasets. When a fit run directly in Materials Analysis completes, its curve is added to Datasets and can be styled, hidden, or removed independently. **Clear fit result** clears the review in Results. An existing fit curve stays in Datasets. The residual plot shares the x-axis of the main plot. Use the export icon beside **Results** to save a PPMS analysis log.

Use **+** on the Datasets toolbar to import files. Select the search icon to open the filter. Searching leaves the visibility checks intact.
Selected-dataset diagnostics appear below it; hover a row for source and warning details.
The Inspector groups dataset settings under **Data**, **Style** and **Analysis**. Open **Display and stacking** in the XRD Datasets pane to adjust stacking. Use the icons at the right of **Interactive plot** to auto-range, toggle the legend or cursor, export the figure or data, or focus the plot. The transfer buttons are to the right of **Analyze** in the work bar. Hover over any icon to see its name. Lattice, occupancy and background controls are under **Analysis**.
Line and marker selectors show samples. Click the color code to open the palette. Marker fill can be set to **No fill**.

`Undo` and `Redo` cover import, duplication, removal, names, ordering,
visibility, styles, and analysis settings. Rapid UI signals are coalesced into
one operation and up to 20 operations are retained. Immutable arrays are shared.
If older array revisions exceed 256 MiB, history is cleared with a notification;
current data is never removed. Graph Editor has its own independent history. `New Session` and
`Open Session` clear history. External source files and files already exported
are never edited by Undo/Redo. The peak-fitting window also has a separate
`Undo Last Fit` for its pre-fit state.

![File menu containing session, I/O, Send to Igor Pro, Undo, and Redo actions](screenshots/27_file_menu.png)

`Save Session As` and other less-frequent actions remain available in `File`,
even when they do not have toolbar icons.

![Help menu with Preferences, both manuals, diagnostics, and About](screenshots/28_help_menu.png)

`Help` contains `Preferences`, `User Manual (English)`,
`ユーザーマニュアル (日本語)`, `Create Diagnostic Bundle`, and `About`.

### Panels and action buttons

In **Datasets**, choose **Detailed** to show each row’s tags, wavelength (where available), and point count on a smaller line below its name. Use **Compact** for a single-line list. Hover over a dataset to read details that do not fit.

The central plot receives extra space when the window grows. Drag the column dividers;
double-click one or choose **View → Reset layout** to restore usable widths. **View → Datasets panel**
and **View → Settings panel** show or hide either side. The same controls are
available at the right end of the work bar. **Focus plot** above the plot or
in **View** temporarily hides both sides. Toggle it again to restore their
visibility and widths. In a narrow window, use the panel buttons or **View**
to open one side at a time. These controls apply to the current workspace.

![The same diffraction series with both side panes temporarily hidden](screenshots/109_xrd_plot_focus.png)

Use the **Inspector** to edit the current file or branch and review its
conditions and style. The editing selection and visibility controls are
independent. XRD's Apply to All controls show the number of XRD datasets
affected, including those hidden by the filter.

Use the eye icons to show or hide all datasets and the up and down icons to reorder the selected item. The display icon opens Compact and Detailed, followed by Search. **Series colors** shows color previews in the palette list. Use the palette icon to edit custom colors and the reverse icon to change color order.

Click a color control and choose **Standard** for a grid of presets or **Custom color** for the continuous palette, lightness, RGB/HSL values, and hexadecimal entry. Both tabs share **Opacity** and show **Current color** and **New color**. A new color starts at 100% opacity.

![Standard color palette and opacity](screenshots/110_color_picker_standard.png)

![Continuous color palette and RGB controls](screenshots/111_color_picker_custom.png)

Under Datasets, **Series colors** expands the optional palette controls. **Apply colors**
changes the selected series; Duplicate / Rename and Remove are separate action groups.
The short diagnostic has a **Details…** button for the complete message.
Import is above the dataset filter. Color-panel and section expansion states are remembered.

A completed analysis opens **Results** automatically. Select its chevron to return space to the graph. MPMS analysis logs can be exported from the Results header.

Use **Analyze** on the work bar to open Peak Fitting, Search–Match or
Sequential Le Bail in XRD. In MPMS and PPMS it opens the selected analysis's
settings. The pinned Fit action runs the analysis shown for the selected dataset or
branch. Expand **Results** under the plot to read the fit or calculation output.
Clear/reset actions remain secondary. In MPMS and PPMS, **View → Residual panel** controls the
residual display independently of refreshing the plot; **View → Restore plot height** restores
its default proportions.

Primary operations use the accent color, supporting actions remain neutral, and deletion
uses a red outline. Stop becomes prominent only while an operation is running. Narrow
windows wrap related button groups together. In Search–Match, adding results is
separate from source/CIF information. Peak Fitting separates Undo, Reset, save/export and
Close; branch editing keeps Add / Use rows separate from Delete and automatic reset.
**Apply and close** commits branch changes and closes the dialog; Cancel discards them.

### 2.1 Interactive plot controls

Use **Preferences → Text & lines** to set separate fonts and sizes for axis titles and tick labels. Both default to Arial. Legends start with a transparent background and border. If a trace crosses the legend, adjust the legend background color and opacity in Preferences.

On Windows, select **Preferences → Appearance → Rendering Engine** and restart the application.
**Compatibility** uses PyQtGraph. **Automatic** tries GPU rendering for supported plots
with at least 1.5 million points in total. **Hardware Accelerated** (default) also tries Direct3D 11 for smaller plots.
It can improve zooming and panning across multiple traces but may increase memory use.
Unsupported markers, line styles, manual downsampling and unavailable GPUs use the compatibility renderer.
Analysis and exports retain the original data. If display problems occur, switch back to Compatibility.

Dropdowns and numeric fields do not change value with the mouse wheel, even while focused.
The wheel scrolls the surrounding panel. Change values by clicking, typing, using keyboard arrows
or the field's step buttons. Wheel zoom over a plot remains available.

The icons above the figure provide **Auto range**, **Show legend**, **Plot cursor**,
**Export figure**, **Export Data**, Graph Editor, Igor transfer, and **Focus plot**.
In the default `Mouse mode: 3 button`, left-drag pans, the wheel zooms, and
right-drag zooms to a rectangular region. Right-click and choose `View All` to
auto-scale both axes. `Plot Options > Legends` toggles the legend. Top and right
spines and inward ticks are visible by default.

On Mac, use **Data and Branches…** to inspect measurement rows, branch boundaries and editable custom columns. See the [Mac workflow guide](cross_platform_en.md#comparing-datasets-and-refining-xrd-series-on-mac).

Mac and Windows use the same analysis plots. Figure export uses the current axis limits.
On Mac, pinch to zoom or use the wheel. Right-click or open **Plot Options** to choose the active
axes, grid lines, legend and cursor. **View All** restores the initial range. On supported plots,
choose **Set fit range** and drag horizontally. Hover over a CIF peak to see its Miller indices and spacing. In Peak Fitting, hover near a reflection to compare calculated and fitted 2θ and spacing, calculated intensity and fitted area.
During XRD refinement, **Fit log** lists Rwp,
individual parameter changes and the largest parameter and area changes for each Le Bail cycle.

The main **View** menu also shows the active Interactive Plot's options,
including axis range, mouse mode, and export. Under **Plot Options**, enable
**Plot Cursor** to show a vertical line. The X position appears beside its
upper end, and each curve intersection shows a marker with its Y value.
The cursor starts off. In XRD, its readout shows 2θ and d using the selected
wavelength. On a 2θ axis, enable **Cu Kα2 and Kβ Guides** immediately below
**Plot Cursor** to treat the cursor as Cu Kα1 and show the two associated
angles as separate guides. TOF requires calibration to show d and 2θ.

Use **Grid** in the plot's right-click menu to show X and Y grid lines independently.
The choice is retained when refreshing the plot or changing its theme.

Enable **Reverse Trace Order** in **Plot Options** to bring the traces at the
top of Datasets to the front of the Interactive Plot. Stacking offsets and
legend entries keep their original order.

**Downsample** reduces display points for smoother interaction with large datasets.
Choose **Auto** or a manual factor, then **Peak** to retain extrema, **Mean** to average
each block, or **Subsample** to take evenly spaced points. Marker series with individual
sizes or reflection labels retain all their points. Automatic reduction and clipping
apply to ascending X series. Manual reduction also supports cooling curves and loops.

Enable **Average** to overlay an orange mean curve. At least two line curves must have
monotonic X values and a shared X range. MDS interpolates onto the first eligible curve's
points within that range, then averages their Y values. Descending curves and unequal
sampling are supported. Marker-only series and reflection overlays are excluded.
Missing values remain gaps. This is a display preview based on the full source arrays.
Dataset processing and exports continue to use the original plotted series.

Right-click `Export...` to open the combined data/vector/raster/Igor export
dialog. Its plots reserve enough margin to keep the top and right spines and
ticks from being clipped.

### 2.2 Colors, lines, markers, and themes

In **Preferences → Appearance**, choose a preview for the application theme. **Follow system** uses the Windows preference. **Interface density** adjusts spacing and control sizes. **Interactive plot theme** can use Light, Dark or Follow application. Use the left-hand list or search to find the rest of the preferences.

Use `Line style`, `Line width`, `Marker`, `Marker size`, `Marker fill`, and the
color control for the selected dataset. Gradient presets assign colors in
dataset order; Custom Gradient accepts explicit start and end colors.

![Preferences in Dark mode with Interactive plot appearance controls](screenshots/19_preferences_dark.png)

`Help > Preferences` contains the following Interactive plot pages:

- `Elements`: title, labels, legend, grid, and four spines.
- `Ticks`: major/minor ticks and optional fixed x/y intervals. Zero selects an
  interval automatically as the view changes.
- `Text & lines`: font sizes, spine/tick/grid widths, tick lengths, and opacity.
- `Light colors` and `Dark colors`: separate colors for backgrounds, text,
  spines, ticks, grid, and legend.
- `Applications`: the optional Igor Pro 10 executable.

`Apply` updates open plots without closing Preferences. `OK` applies and closes;
`Cancel` keeps the last applied state. Settings persist between launches. The
default Dark plot background is `#111827`. `Reset to Defaults` first asks for
confirmation, then resets the theme, plot settings, and external-application
path.

![Applications preferences with an Igor Pro 10 executable](screenshots/32_igor_preferences.png)

If specified, select `Igor64.exe` or `Igor.exe` and press `Apply` or `OK`.
Leaving the path empty uses the Windows `.h5xp` association.

![Quick toolbar using light icons for the Dark theme](screenshots/29_dark_toolbar.png)

The custom outline icons use dark navy in Light mode and light slate in Dark
mode. Hovering adds a restrained background and shows the action and shortcut.

## 3. XRD

### 3.1 Importing measured data

1. Select `XRD`.
2. Choose `.xy`, `.dat`, `.txt`, `.csv`, or `.rasx` with `Import Data`.
3. For three or more numeric columns, select distinct x and y columns.
4. Select the new dataset and verify its right-panel settings.

Whitespace, commas, and semicolons are detected. Comments and nonnumeric rows
are skipped. At least two different numeric columns are required.

RASX is read directly as a ZIP container. The first and second columns of
`Data0/Profile0.txt` are 2θ and intensity. Missing, encrypted, corrupt, or
over-128-MiB profiles are rejected. Dataset behavior after import matches XY.

![Multiple XRD datasets with matching legend, line, and marker styles](screenshots/02_xrd_multidataset.png)

Use **Analyze** in the work bar for Search–Match, Peak Fitting and Sequential Le Bail. Above **Diffraction pattern**, you can reset the range, show or hide the legend, enable the cursor, export data or a figure, and focus the plot. In Search–Match, open **Databases** and click the search icon to filter registered CIFs by name, formula or space group.

### 3.2 X axis, wavelength, normalization, and stacking

`X axis` provides `2θ`, `d`, `1/d`, `TOF`, and `Q`. The scattering vector magnitude Q = 2π/d is in Å⁻¹. Angle-dispersive conversion uses
`d = λ / (2 sin θ)`. `Apply wavelength to all datasets` copies the selected
wavelength to every XRD dataset. TOF uses
`TOF = DIFA·d² + DIFC·d + TZERO` and requires DIFA or DIFC.

Normalization options are None, maximum to 1, maximum to 100, and integral
area; the adjacent action applies one mode to all datasets. Processing order is
background subtraction, normalization, Scale, then Offset.

![Constant-offset XRD stacking on a linear intensity axis](screenshots/01_main_window.png)

`Log Y` requires positive displayed values. In log mode, Constant/Automatic
multiplier stacking multiplies datasets by successive positive `Stack factor`
values: factor 10 gives 1×, 10×, 100×. Linear mode uses additive offsets.

### 3.3 arPLS background

![arPLS background estimate overlaid on measured data](screenshots/03_xrd_background.png)

Select measured data, set arPLS parameters, and press `Estimate`.
Inspect the overlaid estimate, especially at sharp peaks, amorphous humps, and
measurement edges. `Apply` enables subtraction and removes the
preview line; `Clear Background` restores the uncorrected display. Larger λ
generally makes the baseline smoother. Use a convergence ratio between 0 and 1
and a positive iteration count.

### 3.4 CIF editing and simulation

1. Choose a CIF with `Import CIF`.
2. Review `Unit Cell`, `Atom Sites`, and `Simulation` in `CIF Editor`.
3. Edit the space group, cell, sites, wavelength, or 2θ range as needed.
4. Press `Apply and Simulate`.

![CIF Editor with symmetry, lattice, atom-site, and simulation controls](screenshots/04_cif_editor.png)

Crystal-system constraints are enforced: for example, tetragonal cells use
`a = b` and `α = β = γ = 90°`. `Revert Changes` restores the imported content.
`Save Edited CIF As…` writes a new file without overwriting the source.
Uncertainty notation such as `2.38(4)` is accepted and the central value is used.
Cell values with a separated uncertainty, such as `2.38 (4)`, are also accepted.
Chemical names containing Greek letters in database exports are accepted with their original text retained.
Jana CIFs containing a global information block and one structure block can be opened directly. MDS uses that structure for editing, simulation and user-library registration, and retains the other blocks when saving edits. Files containing multiple structures require a CIF with the intended structure selected.

Trigonal CIFs retain the axes used in the file. Hexagonal axes allow editing
`a` and `c`. Rhombohedral axes allow editing the common length and angle.

![CIF simulation with live lattice, scale, FWHM, and occupancy controls](screenshots/05_xrd_cif_simulation.png)

Lattice sliders update peak positions immediately from the current reciprocal
metric. After 90 ms without movement, or when the slider is released, one exact
pymatgen calculation replaces the preview. Obsolete background results are
discarded. `Relative scale` and `FWHM` share the live controls. The step buttons move
lengths by 0.01 Å, angles by 0.1°, and relative scale by 0.1. The default
minimum 2θ is 1 degree. Numeric boxes permit ordinary caret insertion and apply
after Enter or focus change.

`Site occupancy` changes the selected site's occupancy between 0 and 1. A
site-resolved structure-factor cache updates intensities immediately; exact
calculation confirms the result after movement stops. The cache and edited CIF
state are retained in the session. Hovering a simulated peak shows hkl and d.
Valid partial occupancies are accepted without a confirmation dialog.

The simulation uses the selected wavelength and symmetric Gaussian broadening.
Its default is line only, without markers. Choose **Cu Kα1/2** in `Wavelength preset` to include
the doublet in broadened CIF profiles; the wavelength field shows Kα1.
The CIF Editor also provides **Simulation → Radiation**. Initial simulation, CIF editing and
Apply Wavelength to All retain the chosen radiation. Unbroadened displays also show both components.

![Particle size and strain controls with the grain dimension icon](screenshots/113_particle_size_strain.png)

For a selected simulated CIF, use **Analysis > Particle size & strain** to add
Gaussian broadening. Enter coherent crystallite size in nm and isotropic strain
in percent. A zero value disables that contribution. Use
**Analysis > Preferred orientation** to change relative reflection intensities.
Enable the checkbox, choose plates or needles, enter the (h k l) orientation
plane, and adjust Alignment. A value of 1 gives random orientation, and lower
values give stronger alignment. The plot updates as you commit each value.
The settings are saved with the simulated phase in the session.

### 3.5 XRD Peak Fitting

1. Import an angle-dispersive XRD measurement and open **Peak Fitting**.
2. Peak Fitting uses measured intensities before background subtraction. For MDS, select **Background → arPLS background** to set smoothness, convergence ratio and iteration limit. For GSAS-II and FullProf choose the background and lattice components in engine settings. Symmetry-equivalent components remain linked.

   ![Background controls for the MDS engine](screenshots/96_xrd_fit_background.png)

3. Choose MDS, GSAS-II or FullProf. For multiple phases or work without a CIF, open **Le Bail phases…** and enter a space group and starting cell per phase or copy them from imported CIFs. Peak positions require initial cell lengths in Å and angles in degrees.

Saved results remain available without the external engine. Configure the matching engine in the Qt application before rerunning. External fits are read-only in the native macOS interface. MDS never switches automatically to its built-in engine.
4. Set radiation, fit range and excluded ranges.
   **Cu Kα1/2** fits a Bragg-constrained pair with an adjustable intensity ratio (default 0.5).
5. Use **Parameters** below the plots to select what to refine and verify initial values and bounds.
6. In `Reflection Groups`, choose `Refine area` for each Le Bail group.
7. Press **Run Fit** below the fit settings. Inspect **Fit log**, the calculated pattern, and residual below the plots.
8. The fit result stays in Peak Fitting. Use **Apply Result to Simulation** to update the existing CIF simulation with selected values. Save the fit data and export the figure or log. Drag the divider below the residual plot to resize the results area. The parameter column headings open a right-click menu for optional columns.

Reflection Groups always lists CIF Bragg peaks inside the Fit range and outside
Excluded ranges, including group, phase, hkl, calculated/fitted 2θ and d,
intensity/area, FWHM, and status. Editing either range refreshes the rows
immediately. Group-area refine controls are only in this table; the Parameters
table identifies those rows as managed by Reflection Groups.

In the built-in engine, a fitted reflection area is the total
area of its two Cu components.

![Fit log with the Le Bail cycle results and parameter changes](screenshots/06b_peak_fitting_progress.png)

During calculation the button becomes **Stop Fit**. Cancellation occurs at a
safe calculation boundary. Post-fit `Standard Error` follows `Current value`.
Missing or unstable errors can indicate inadequate range, correlation, bounds,
or signal.

Peak positions approximately follow
`2θcalc = 2 asin(λ/(2d)) + zero shift + displacement·cos(θ)`. The residual is
`observed − calculated`. A small Rwp alone does not validate a crystal structure.
`Undo Last Fit` restores the state immediately before the latest Run Fit.
`Reset to Initial` asks for confirmation before discarding ranges, options,
parameters, and the current result.

**Repeat and restore fits**

Change refinement flags in Results → Parameters and run again from the latest parameters. External flags such as Cell apply to groups. Intensities are extracted anew. **Restore…** keeps up to 12 snapshots in the Peak Fitting window or per measurement in Sequential Le Bail. Use **Use fit as start** in the sequence to set starting values. Restoring after a strategy change may require recalculation. Atomic coordinates and phase fractions are outside the scope of these fits.

**FullProf**

In FullProf settings select the folder containing fp2k and test the connection. GSAS-II and FullProf each have local presets. Save, load, overwrite or delete presets independently of the installation path.

FullProf extracts intensities. MDS varies cell, instrument, sample and background terms between batch runs. The counter shows actual batch calls. Width, strain and background peak conventions differ between engines. When Z or directional broadening is active, each reflection uses one of up to 99 profile blocks across all phases. Narrow the range if this limit is exceeded. Multiphase FullProf fits share size and strain settings.

### Using GSAS-II for Le Bail fits

Peak Fitting and Sequential Le Bail default to MDS. Both also support a separate local installation of GSAS-II.

1. Select GSAS-II and open its settings. Choose a trusted installation folder. For a separate Python environment, use advanced settings and optionally specify the parent of `GSASII`. Test the connection to run a small diffraction calculation.
2. Select a pattern and CIF, wavelength and range. Only the space group and starting cell pass from the CIF to GSAS-II. Atomic coordinates and occupancies are unused. Refine Lam for monochromatic data or the intensity ratio for the fixed Cu Kα doublet.
3. Match the sample corrections and radius (mm) to your geometry. Set instrument widths, asymmetry, background, size (µm) and microstrain as needed. Background terms fit what remains after preprocessing. Mustrain affects widths and HStrain affects positions. Refine Cell and HStrain separately per pattern.
4. Select refinement flags in GSAS-II settings. Sequential fits sum the enabled stage cycles for intensity extraction and refinement per pattern. MDS stage-specific flags, bounds, robust loss and intensity carryover do not apply. Check version and convergence in the log and inspect residuals. Reflection Fobs² is a squared structure factor, distinct from peak area.

### Sequential Le Bail

In XRD, use **Analyze → Sequential Le Bail…** to refine a series of
angle-dispersive patterns using a CIF phase. Use **Datasets…** to
check patterns, set their order, and enter conditions such as pressure or
temperature. Conditions can be pasted, imported from CSV or extracted from names
such as `scan_10p3GPa.xy`. Review the extracted values before running.

Choose the phase, radiation and initialization mode. Under **Refinement strategy**, enter the lower and upper 2θ limits or drag the highlighted range on the pattern. With **Use measured limits** selected, each scan uses its own measured range. Use **Edit Strategy…** to select the background, refinement stages and quality limits. Run **Preflight
check**, then **Run Sequence**. When a pattern needs review, inspect the residual
and fit log. You can reject it, adjust its settings and refit it, or continue
with the remaining patterns. Only accepted results seed subsequent fits.

![Sequential Le Bail fitting of three synthetic diffraction scans](screenshots/105_sequential_le_bail.png)

Under **Fit range**, enter any angular intervals to omit in **Excluded ranges**, for example `25-27, 43.5-44.2`. The pattern and residual previews shade the omitted intervals. In **Pattern**, expand **Results → Sequence** below the plots to select a scan
and compare its condition, status and Rwp. The Parameters, Reflections and Fit log
tabs describe that scan. If a pattern requires review, the reasons appear above its plot, including any exceeded Rwp threshold. **Trends** plots cell and fit metrics against the condition. **Results** lists
values and fit quality. **Diffraction Map** aligns patterns on a common
diffraction axis. Enter semicolon-separated HKLs such as `1 0 0; 1 1 0` to overlay named reflection tracks. **Send to Graph Editor** transfers the map and tracks together. The checked and unchecked list icons above **Patterns**
select or clear all patterns. The sequence is saved with the session.
Use the export icon or the **Send to Graph Editor** graph icon to use the
results elsewhere. Sending **Pattern** preserves the colors and line styles.
Graph Editor displays the residual below the fit and keeps its original
values in the Wave.

![Lattice trend for the synthetic diffraction series](screenshots/106_sequential_trends.png)

![Diffraction map with two labeled HKL tracks](screenshots/107_sequential_diffraction_map.png)

![Refinement strategy showing background and 2θ fit range settings](screenshots/108_sequential_strategy.png)

### 3.6 Phase Search–Match with an offline reference database

![Offline phase search using a generated NaCl reference and diffraction pattern](screenshots/90_xrd_phase_search.png)

Search compares observed peaks with stored reference diffraction data. Normal searches need neither
CIF downloads nor recalculation of all COD structures. Element constraints are optional.

#### Install a reference database

1. Open **Analyze → Search–Match… → Reference Databases…**.
2. **Open official download page** links to the [QualX COD inorganic dataset](https://zenodo.org/records/23297507).
   Download `cod_inorg.zip` and select **Install / Import ZIP…**. Allow space to expand the approximately
   319 MB archive. The database is supplied separately from the EXE.
3. Alternatively, select **Use database folder…** or **Use existing .sq database…**. Existing QualX
   installations can be referenced without copying. Keep all four companion files together.
4. In the **COD Inorganic** section, confirm **Ready**, entry count and version. **Verify** checks integrity; **Open Database Folder**
   opens the location. **Remove registration** retains the files. **Stop** cancels import/verification.

![Reference installation, verification, provenance and license information](screenshots/92_xrd_reference_database.png)

The 2026-07 distribution contains 88,312 IDs. One entry, COD 4124738, has no stored reference peaks;
88,311 can therefore participate in diffraction matching. Database Information exposes source,
version, content identity and terms. The processed dataset is CC BY 4.0; original COD data are CC0.
Cite the references listed in that screen when reporting research using these data.

#### Step 1: review observed peaks

1. Select an experimental XRD dataset and open **Analyze → Search–Match…**.
   The current experimental selection is the default.
2. Confirm radiation, wavelength and 2θ limits in **Step 1 · Observed peaks**. **Cu Kα1/2** is the
   first/default radiation. Change it to match the actual measurement when necessary.
3. The teal **Detect peaks** estimates/subtracts background, evaluates noise and fits peaks without
   changing source data. Pale gray shows intensity before automatic subtraction. **Use fitted peaks**
   reuses a saved fit belonging to the same dataset.
4. Cu doublets use a joint Gaussian fit with constrained positions, one physical reflection per pair,
   and Kα1 centers for matching. Representative wavelengths are 1.540598 Å and 1.544426 Å; the default
   Kα2/Kα1 ratio is 0.5. `Cu Kα average` remains a single effective wavelength.
5. Increase `Minimum signal / noise` or `Detection prominence` to suppress noise. **Advanced…** exposes smoothing/noise σ, minimum/maximum FWHM, peak σ, background smoothness and
   Cu intensity ratio. Smoothing σ, peak σ and FWHM are degrees; noise σ uses measured intensity units.
   Noise σ = 0 estimates noise; Peak σ = 0 fits the width, while a positive value fixes it. Re-run
   **Detect peaks** after changes. A red **Stop** is available during detection.
6. Uncheck peaks to exclude them. **Step 2** becomes accessible only after successful detection or
   reuse of fitted peaks. Detection starts automatically and stays on Step 1. Reopen a dataset with current search results to resume at Step 2. Click a results column header to sort in either direction.

![Review peaks in Step 1 before enabling Step 2](screenshots/91_xrd_phase_peaks.png)

#### Step 2: search candidates

Drag the dividers in the results area to give more room to the candidates, plot, or details. Hover over a reference ID to see its full value.

1. Database defaults to **COD + MP + User CIF**; **COD**, **MP** and **User CIF** are also available.
   Installed sources are searched together and interleaved by MDS Match Score. Elements are optional: Required means all specified elements must occur;
   Allowed permits subsets. For example `Na Ca Cl O` includes Na–Cl phases. Excluded elements,
   formula, exact COD IDs, space group, crystal system and volume filters are supported.
2. Confirm the peak tolerance. Open **Advanced search settings** for COD IDs, crystal system, cell volume, reflection grouping and fixed zero shift.
   Set the calculation range in Step 1. The endpoints default to the measured 2θ range. Search corrects rounding at those endpoints and shows the available range if a limit is set outside it. `Retrieval candidates per database`
   controls detailed matching (default 1,000); `Number of ranked results` controls retained rankings
   (default 100). Increase these when investigating minor phases or broader candidate sets.
3. The teal **Search candidates · score and rank** and **Stop** are inside Step 2. Search retrieves
   candidates from stored peaks, then evaluates MDS Match Score. Cancellation does not apply partial results.
4. Only phases with assigned reflections and score at/above `Minimum match score` (default 50) appear.
   Change the threshold without searching again. Different COD IDs/structures retain their identities
   even when formulae are identical.
5. Check candidate rows or **Ctrl-click** to select several phases. All selected sticks appear together,
   with a separate color per phase. Matched circles use the same phase color; a peak matched by more
   than one phase takes the color of the stronger calculated reflection on the shared intensity scale.
   Matched and red unexplained circles are filled and sit slightly above the observed peaks.
   Gray marks excluded peaks. Purple predicted-but-unobserved markers appear only for a single selected phase.
   **Ctrl + mouse wheel** changes stick height only.
   **Open source** opens the reference entry. **View CIF / structure** fetches that single CIF only
   when requested: the reference database has no atomic coordinates.
6. **Add calculated pattern to XRD** adds
   broadened simulated profiles for every selected phase. Missing CIF structures are retrieved or read
   from the matching local database first. Cu Kα1/2 produces a doublet profile. Cancellation or failure
   adds no partial batch.
7. **Add matched markers to XRD** adds phase-colored markers; **Add phase ticks to XRD** adds equal-length
   reflection ticks below the pattern. Doublet ticks use the Kα2/Kα1 length ratio.
   Both appear as children of the measured dataset in Datasets. Select each child to change its color,
   marker, size, visibility and **Phase annotation position**. **Above peak (%)** adds the same constant
   clearance to each local peak top: the selected percentage of the parent's maximum displayed intensity.
   The default is 2%. **Below pattern (%)** adjusts the tick baseline relative to the parent intensity range, starting at 6% with 4% spacing between phases.
   Ticks are vertical-line markers: **Marker size** controls their length while retaining the doublet ratio.
   **Marker fill** sets the interior color (`none` leaves it unfilled). Matched markers also offer **dagger (†)**.
   In **Reflection labels**, enable **Show reflection labels** to display indices above matched markers.
   Labels are hidden initially, use Arial, and rotate 90° counterclockwise by default. The start of each
   label remains at its 90° position as the angle changes: the text rotates around a fixed start point.
   At 90° the text is centered horizontally over the marker.
   Labels also work with **Marker = none**.
   Initially only the index of the strongest calculated reflection is displayed for each detected peak;
   enable **Show all reflection indices** to show every assigned index. **Include composition** prefixes
   each label with the phase composition, followed by its indices. Set the font, font size, text color and
   angle in the same group. If indices are absent from the reference, MDS reads the corresponding CIF
   when labels are first requested and displays the labels as soon as loading finishes, without a second click.
   Unavailable indices remain blank. Tick outlines start at width 0.1; **Marker stroke width** adjusts
   the marker outline independently of **Line width**. **Marker size** adjusts the tick length.
   **Send to Graph Editor** and **Send to Igor Pro** retain visible index labels as editable,
   trace-attached text, including their font, color and rotation.
   Marker clearance uses the observed local peak maximum, so an underestimated fit height does not
   place markers on the measured curve.
   Marker positions follow the parent's background subtraction, scale, offset, normalization and stacking.
   Saving the session retains the children and their settings. Reapplying an annotation updates its
   positions while preserving its custom style. Deleting the parent also removes its annotation children.

From back to front, the search plot draws the faint pre-background curve, the corrected
measurement, peak markers and the selected phase sticks. Candidate changes and redraws retain
this order.

Use **Register CIF files… / folder…** in `Databases` for user structures. Registration copies
contents; re-register edited CIFs. Only user CIFs require calculation, with unchanged content/conditions
reused. Removed registrations disappear at the next search. User CIFs are never uploaded.

#### Saving and interpreting scores

Saving `.mdss` retains peaks/background, settings, reference version/identity, rankings, assignments,
selected phases and reference sticks, without embedding the entire database. Saved results remain viewable
if the database is missing; new searches require registration.

**MDS Match Score** is a 0–100 ranking, not a probability or the QualX FOM. Weights are 35% position,
30% observed intensity coverage, 20% reference coverage and 15% intensity agreement. One-to-one
assignments penalize missing strong predictions; excluded peaks do not contribute. Inspect preferred
orientation, overlaps and non-Gaussian profiles. This feature does not perform simultaneous multiphase
optimization, quantitative phase fractions or unknown-cell indexing.

#### Combined COD and Materials Project search

![COD and MP reference structures ranked together](screenshots/93_xrd_mp_supplement.png)

![Register and verify a local MP index](screenshots/94_xrd_mp_database.png)

First register an index through **Reference Databases → Import MP Index…**.
Download the COD ZIP from GitHub Releases. MDS does not currently distribute MP database ZIPs, pending the contact about acknowledgements described in the MP Terms. The following MP import instructions apply only to lawfully obtained compatible indexes.
For COD, use **Reference Databases → Install / Import ZIP…**. For MP, put both ZIPs in one folder,
keep their names unchanged, and select either one in **Import MP Index…**. MDS restores and verifies
the complete database; manual extraction or joining is unnecessary. Missing/mixed/corrupt parts
produce an error and retain the previous registration. Existing SQLite indexes can also be registered.

**COD + MP + User CIF** searches installed sources on equal terms and sorts all results by
MDS Match Score, regardless of the number of COD matches. Missing sources are reported while
available sources continue. Choose **COD** for COD-only searches. Red registration-removal buttons
ask for confirmation and retain database files. The search window supports maximization.
If fewer than ten assigned candidates meet the score threshold, it is automatically lowered to show
up to ten available positive-score candidates. The actual cutoff and adjustment are displayed;
scores and chemical constraints are unchanged. You can still change the cutoff manually.

- MP candidates are labelled **MP — DFT-relaxed**, distinguishing computed structures from experimental references.
- **MP isotropic lattice range (±%)**, initially ±1%, permits a small DFT cell mismatch. The correction
  incurs a score penalty and appears as **Cell scale**. It is separate from **Fixed zero shift**.
- Matching markers stay in the search window until **Add matched markers to XRD** is used; unexplained markers are not added to the main plot.
- Compare the combined ranking with **Source rank**. A shared **Possible group** marks similar composition,
  space group and cell, without proving structural identity or removing separate records.
- **Hull (eV/atom)** provides stability context; metastable candidates are not excluded.
- **View CIF / structure** shows the original local DFT structure; **Export selected CIF…** saves it.
  Search-scale corrections are recorded separately and are not silently applied to the exported structure.
- **Stop** is subdued while idle and highlighted during a search.

An MP match does not establish experimental phase identity. Inspect correction size, measurement range
and unmatched peaks. See the [Materials Project setup/build guide](https://github.com/tanabe0719/MaterialsDataStudio-public/blob/main/docs/phase_search/materials_project.md).

## 4. MPMS

### 4.1 DAT import and sample information

Open a Quantum Design DC DAT in `MPMS`. The importer reads `INFO, WEIGHT` from
`[Header]` and temperature, field, and moment from `[Data]`. Verify or correct
sample mass in mg. Applying a formula calculates molar mass and
`n = mass(mg)×10⁻³ / molar mass(g mol⁻¹)`.

### Selecting files and branches

Datasets shows the source file as a parent and ZFC/FC, field blocks or M–H sweeps as children.
Select a child to edit Style or Analysis. Visibility, appearance, fit settings and results are independent for each child.
Sample mass, formula and molar mass are shared across all branches from the same file.

Right-click the parent and choose `Manually configure branches…` to inspect the original data table and graph.
Select raw table rows or drag the graph interval; use `Add branch`, `Use selected rows`, or `Delete branch`.
Edit names and inclusive first/last rows directly in the branch list. Row numbers start at zero.
Use `mt` for M–T or `mh` for M–H in Mode. `Apply` commits; `Cancel` leaves the branches unchanged.
Removing a branch retains the parent's original data. Older session results remain on the parent and are not reassigned to a different subset.

![Edit branches with the original data table and graph](screenshots/92_measurement_branch_editor.png)

### 4.2 M–T, ZFC/FC, and Curie–Weiss

![MPMS M–T view with ZFC/FC segments and style controls](screenshots/07_mpms_mt.png)

Choose `M`, `χ`, `χT`, or `χ⁻¹`. The χT view multiplies the molar susceptibility by the temperature in kelvin at each point. Molar susceptibility is
`χ = moment / (field × amount)`. Values near χ = 0 make χ⁻¹ diverge.

MDS assumes zero-field cooling before acquisition. Initial warming in a field is ZFCW, cooling in a field is FCC, subsequent warming in the same field is FCW and zero-field cooling is ZFCC. Fields within ±2 Oe count as zero. Right-click the parent file and use **Manually configure branches… → M–T protocol** to override each branch independently. `View All` restores both segments after zooming.

![Curie–Weiss fit with residual](screenshots/08_mpms_curie_weiss.png)

Select the FC or ZFC child in Datasets, set the temperature range in Analysis, optionally fix C or χ0, and fit
`χ = χ0 + C/(T−θ)`. The displayed inverse curve uses the inverse of the same
model. `μeff = √(8C)` assumes cgs molar susceptibility. Always inspect the fit
range and residual. The **Results** table lists fit values, standard errors, units and fixed parameters. PPMS fit tables show the corresponding quantities for each method.

### 4.3 M–H

![MPMS M–H with field/magnetization units and sweep selection](screenshots/09_mpms_mh.png)

M–H detects field sweeps in acquisition order. Field units are Oe, kOe, or T;
magnetization units include emu, emu g⁻¹, emu mol⁻¹, and μB f.u.⁻¹. The
conversions are 1 kOe = 1000 Oe and 1 T = 10000 Oe. Mass and molar units require
correct sample information.

## 5. PPMS Heat Capacity

### 5.1 Import and preprocessing

In `PPMS > Heat Cap.`, import a DAT containing Field, Sample Temp, and Samp HC.
Formula and mass convert raw µJ K⁻¹ to J mol⁻¹ K⁻¹. Adjacent pairs within 0.1 K
and 100 Oe are averaged, including temperature, field and heat capacity.
Independent uncertainties propagate as sqrt(sigma1^2 + sigma2^2) / 2, not a simple mean.
An unmatched final point is retained, and exports preserve corresponding original row bounds.
Old averaging caches and fits are invalidated with a warning; re-run affected fits.
Initial branches split at adjacent field changes greater than 100 Oe. Add temperature intervals in the manual branch editor when needed.

Datasets shows field branches beneath the original file. Sample information is common to the file;
Style, analysis parameters and results belong to each selected child.
Right-click the parent to add, remove or rename branches, or split a temperature interval.
In this dialog, toggle `Average adjacent pairs` for each branch while inspecting the preview.
Averaging never crosses a branch boundary; disabling it uses the original individual measurements.

### 5.2 Cp–T and C/T–T²

![Heat-capacity Cp–T tab with multiple field segments](screenshots/10_heat_capacity_cp.png)

Switch with the `Cp–T` and `C/T–T²` tabs. Dataset color, line, marker, and
`Marker fill` work like other modules.

![Low-temperature C/T–T² fit and residual](screenshots/11_heat_capacity_low_t.png)

The low-temperature model is `Cp/T = γ + βT²`. `Fix gamma to 0` constrains γ.
For formula-unit atom count n,
`ΘD = [12π⁴nR/(5β)]^(1/3)`. β must be positive for a real Debye temperature.
Exclude transitions and other contributions that invalidate the linear model.

### 5.3 Debye–Einstein and entropy

![Debye–Einstein fit with fixed values, result, residual, and entropy](screenshots/12_heat_capacity_debye_einstein.png)

The lattice model is `Cp = γT + wD CD(T,ΘD) + Σwi CE(T,ΘEi)` with zero to two
Einstein terms. Parameters can be fixed or refined, with atom-count weight
constraints and fit/exclusion ranges. Inspect the residual.

Entropy integrates the displayed `ΔCp/T` by the trapezoidal rule after averaging
duplicate temperatures. It depends on the lattice reference, lower limit, and
treatment of unmeasured low-temperature data.

## 6. PPMS Electrical Resistivity

### 6.1 Import, Bridge, and geometry

`PPMS > Resistivity` detects resistance or resistivity columns for Bridges 1–4.
The available geometry correction is only `width × thickness / contact length`:
`ρ(Ω cm) = R(Ω) × width × thickness / contact length`. Keep all lengths in cm.
Input Ω m is multiplied by 100; mΩ cm is multiplied by 10⁻³.

Datasets has three levels: source file → Bridge → branch. Bridges containing only invalid values are omitted.
Select a child for geometry in Data, line/marker appearance in Style and fitting in Analysis.
There are no additional Bridge or branch selectors in the right column.
Right-click the source file to add, remove, rename or change branch bounds against the raw table and graph.
Manual Mode is `rho_t` for temperature sweeps or `rho_h` for field sweeps.

### 6.2 ρ–T, Arrhenius, and VRH

![Resistivity ρ–T tab and Bridge Controls](screenshots/13_resistivity_rho_t.png)

Switch between `ρ–T` and `ρ–H`. ρ–T segments use 0.05 K and ρ–H segments use
50 Oe to classify decreasing, constant, and increasing intervals.

![Arrhenius linearized fit and residual](screenshots/14_resistivity_arrhenius.png)

Arrhenius fitting uses `ln(ρ) = ln(ρ0) + Ea/(kBT)` and fits ln(ρ) against 1/T.
`Ea = slope × kB`, where `kB = 8.617333262×10⁻⁵ eV K⁻¹`.
`Run selected linearized fit` requires a child branch selected under its Bridge in Datasets, a temperature range, and positive finite data.

![Mott VRH linearized fit and residual](screenshots/15_resistivity_vrh.png)

For Mott VRH dimension d, `p = 1/(d+1)` and
`ln(ρ) = ln(ρ0) + (T0/T)^p`; `T0 = slope^(1/p)`. Compare residual structure,
range, and physical transport mechanisms, not only R². Nonpositive values
cannot be logarithmically transformed.

### 6.3 ρ–H

![Resistivity ρ–H with field sweep selection](screenshots/16_resistivity_rho_h.png)

ρ–H compares field-sweep segments; changes of at most 50 Oe are constant. The
current version has no dedicated Hall coefficient, carrier density, or critical
temperature analysis.

## 7. PPMS Custom Plot

### 7.1 Importing an arbitrary DAT

Select `PPMS > Custom Plot` before dropping or opening a DAT. Heat-capacity DATs
opened here remain in Custom Plot. Sample weight comes from `[Header]`; every
`[Data]` column is retained. Formula-to-moles behavior matches MPMS.

![Custom Plot with all columns, arbitrary x/y, and scrollable symbols](screenshots/17_ppms_custom_plot.png)

Duplicate, delete, or edit a selected working column. These operations do not
rewrite the source DAT.

### 7.2 Column Calculation

Name a column, copy symbols from the vertically scrollable `Available symbols`,
enter an expression, and calculate. Available functions include `abs`, `sqrt`,
`exp`, `log`, `log10`, `sin`, `cos`, `tan`, `minimum`, `maximum`, and `where`,
with constants `pi` and `e`. Arbitrary Python statements, attribute access, and
file operations are prohibited.

### 7.3 Curve Fitting

![Custom Plot formula-based curve fitting and results](screenshots/18_ppms_custom_fit.png)

Choose numeric x/y columns, enter a formula such as `a*x + b`, and set the x
range. Unknown names become fitted parameters. Review values, standard errors,
R², curve, and residual. Strong nonlinearity, correlation, or singularities can
prevent convergence; dimensional consistency remains the user's responsibility.

## 8. Tools

`Tools` lists only implemented utilities: `Molecular Weight Calculator`,
`Shannon Radii`, `RASX Converter`, and `Graph Editor / Igor Import`.

![Tools drop-down menu](screenshots/23_tools_launcher.png)

Tool windows are nonmodal, permit simultaneous main-window use and multiple
instances, and do not minimize with the main window. Their output files are not
part of session Undo/Redo.

### 8.1 Molecular Weight Calculator

![Independent Molecular Weight Calculator](screenshots/24_molecular_weight.png)

`Calculate` uses the shared formula parser and atomic masses. Formula and molar
mass are appended to `Calculation history`; remove rows with `Delete Selected`
or erase the list with `Clear History`. The history lasts only for that tool
window. Parentheses, decimal stoichiometry, and middle-dot adducts such as
`CuSO4·5H2O` are supported.

### 8.2 Shannon Radii

The periodic table can display element blocks, atomic radius, covalent radius, or Pauling electronegativity. The scale shows the range and units, and gray indicates a missing value. Selected element shows the three tabulated properties. Covalent radii use [Cordero et al. (2008)](https://doi.org/10.1039/B801115J) values from pymatgen.

![Shannon Radii with Fe selected in the periodic table](screenshots/25_shannon_radii.png)

Select an element to list oxidation state, Coordination, spin state, ionic
radius, and crystal radius in Å from pymatgen's bundled
`Element.data["Shannon radii"]`. The periodic table is colored by s/p/d/f block,
and the element summary includes Pauling electronegativity from
`Element.data["X"]`.

Click any table header to sort. Coordination sorts by the numeric value of its
Roman numeral (I, II, III, IV, …), including pymatgen's suffixed coordination
labels, rather than lexicographically. Alternating rows and content-aware widths
keep the table readable.

### 8.3 RASX Converter

![Batch RASX Converter](screenshots/26_rasx_converter.png)

Drop `.rasx` files or use `Add Files…`, choose XY (default) or DAT, optionally
select a common output folder, then press `Convert All`. The safe XRD RASX parser
writes the first two Profile0 columns as tab-delimited 2θ and intensity. Source
files are unchanged. Existing outputs are skipped unless `Overwrite existing
output files` is deliberately enabled. Review each success/failure in the log.

### 8.4 Igor PXP Viewer

The independent **Graph Viewer / Graph Editor** imports Igor experiments and supports
wave/table browsing, graph editing, drawing, calculations, fitting and figure/data export.
The original experiment stays unchanged; editable work is saved separately as `.mdsg`.

Open **Tools > Graph Editor / Igor Import**, or drop `.pxp`, `.mdsg`, `.h5xp` or `.ipf`
onto the main window. IPF opens a conversion preview, never automatic execution.
Use **File > Send to Graph Editor** or the graph-and-pencil toolbar
icon to transfer the current main plot without requiring Igor Pro.

Use **Graph > Create Graph from Template…** to create an editable figure from measurement files or existing waves. [Templates and instructions](graph_viewer_manual_en.md#create-a-graph-from-a-template)

For all detailed instructions, open the viewer's **Help > Graph Editor Manual (English)**
(F1) or its Japanese manual. Python, allowed modules and the mds API are under
**Help > Python / mds Help…** in the same viewer.

## 9. Sessions

The Windows distribution registers MDS as an available handler for `.mdss` sessions, `.mdsg` graph documents, and `.xy`, `.ras`, and `.rasx` data files.
Choose Materials Data Studio for each extension in Windows Settings → Apps → Default apps.
Preferences → Applications → `Register MDS / open Windows Default Apps` also opens this setup.
After selecting the defaults, double-click files in Explorer to open them. Each file type has a distinct icon.
If you move the application folder, launch MDS from its new location to update registration.


A `.mdss` session stores imported data, display state, and analysis settings.
`New Session`, `Open Session`, and `Save Session` are in both File and the quick
toolbar; `Save Session As` is in File.

![Save Session As file dialog](screenshots/20_session_save_dialog.png)

Sessions are ZIP containers holding JSON, NumPy arrays, and required source
content without Python pickle. Unsafe paths, missing required arrays, newer
schemas, excessive member counts or expansion sizes, large manifests, and
extreme compression ratios are rejected before extraction. Legacy `.mdsession`
files remain readable; new files use `.mdss`.

Sessions saved by v0.15.2 require its newer session format and
cannot be opened in older MDS versions. Existing sessions remain readable; keep
an original copy when you need to continue using an older version.

![Open Session file dialog](screenshots/20b_session_open_dialog.png)

Keep source instrument DAT/CIF files, the application version, and exported
results beside long-term session archives.

### 9.1 Automatic recovery

An unsaved workspace containing data is copied to the application recovery area
about every 60 seconds. Atomic saving is used without changing the normal save
path. Saving, New, Open, and normal shutdown remove the current recovery copy.
The next launch offers a copy left by a process that is no longer running.
Independent candidates are offered newest first. No keeps a candidate and offers the next;
Cancel preserves all remaining candidates. Failed recovery copies are never deleted automatically,
and successfully recovered originals remain until explicit saving or clean closing.
Old copies are not removed merely because of age. Windows process queries send no signals
and check process start time against the snapshot to detect reused PIDs.
Recovery does not replace normal saving.

### 9.2 Source repository and publication safety

Do not commit measurements, sample names, unpublished conditions, sessions,
exports, credentials, keys, or environment files. `.gitignore` excludes common
private-data and build paths. `docs/demo_data/` contains synthetic manual/test
data. Materials Data Studio processes locally and has no telemetry or automatic
upload, but files manually placed in cloud or GitHub locations follow those
services' access rules. Inspect `git status` before every commit.

## 10. In-application User Manuals

![Searchable in-application User Manual dialog](screenshots/22_user_manual_dialog.png)

F1 or `Help > User Manual (English)` opens this English manual by default.
`Help > ユーザーマニュアル (日本語)` opens the Japanese edition in the same
searchable reader. Enter text in `Find in manual…` and press Enter or
`Find Next`. Search wraps at the end and reports `Match found`,
`Wrapped to start`, or `No matches` without closing the window.

The linked Contents navigate within the selected language edition. Images are
bundled and require no network connection. External web links, if present, open
with the default browser.

## 11. Output

### 11.1 Numeric data

`File > Export Data`, Ctrl+E, and Interactive plot `Export...` open the same
`Export Interactive Plot` dialog. The `Data` page initially selects all visible
curves. Deselect unwanted curves, choose CSV, TSV or ITX (Igor Text), and save. ITX preserves the original point count for each curve as a pair of double-precision x and y waves. Each curve uses
named x/y columns; shorter curves leave blank cells.

![Shared Export Interactive Plot dialog opened from File or Ctrl+E](screenshots/21_data_export_dialog.png)

### 11.2 Figures

`Export Figure` uses the module's publication-figure controls. Select size,
DPI, file type, and transparent background where available. SVG and PDF preserve
vectors; PNG, TIFF, and JPEG are raster formats. Verify labels, units, crop,
legend, line widths, and resolution after export.

### 11.3 Interactive plot context-menu export

![Data export page with individually selectable visible curves](screenshots/30_interactive_export_data.png)

The combined dialog has four pages:

- `Data`: CSV, TSV or ITX for selected visible curves.
- `Vector image`: SVG or PDF, physical width/height, and transparency.
- `Raster image`: PNG, TIFF, or JPEG, physical size, DPI, and transparency.
  JPEG disables transparency.
- `Igor H5XP`: saves editable waves, trace styles, axes, ranges, legend, and a
  native Igor graph without launching Igor.

![Raster export settings for format, dimensions, DPI, and transparency](screenshots/31_interactive_export_raster.png)

![Igor H5XP export page](screenshots/33_interactive_export_h5xp.png)

Image export uses the visible x/y range and the active Light/Dark plot settings.

### 11.4 Send to Igor Pro

`File > Send to Igor Pro` or **Send to Igor Pro** in the work bar converts the current XRD/MPMS/PPMS Interactive plot into an HDF5 Packed
Experiment (`.h5xp`) and opens it in Igor Pro 10 without a destination dialog.
Every dataset marked as visible in the current workspace also contributes its raw and processed columns as waves, even if it is not in the current plot.
Where sample/geometry settings permit, derived susceptibility/inverse susceptibility, magnetization, resistivity and molar heat-capacity columns are included.
Dataset folders and Raw / Processed / Derived prefixes distinguish them. Derived columns that require missing sample dimensions are omitted; original data and plotted curves remain transferable. These additional waves do not add graph traces; the graph retains the plotted curves.

Visible x/y values, names, lines, markers, colors, labels, legend, fixed ranges,
and linear/log state become editable Igor waves and a native graph. Visible XRD
CIF phases include Bragg-position waves and marker traces.

Transferred graphs set all ticks inward (`tick=2`), show top/right frames
(`mirror=1`), and omit units from tick labels (`tickUnit=1`). Other explicitly
mapped settings and Igor defaults remain unchanged.

Configure Igor in `Help > Preferences > Applications`, or leave it blank to use
the Windows association. Each transfer writes a unique temporary file below
`%TEMP%\MaterialsDataStudio\IgorTransfer`. Files older than seven days are
cleaned on a later transfer. A generation error prevents launch; a launch error
retains the valid file and reports its path. Send to Igor does not change the
MDS session or Undo/Redo state. Save the experiment from Igor when required.

### Opening documents in a running application

In **Help > Preferences > Applications**, enable **Reuse the running app when opening MDS documents**, then restart MDS.
Opening another MDSG then uses a new independent Graph Editor window. An MDSS opens in a separate main window, preserving the workspace already open.
The setting is off by default. Start with `--new-instance` when an independent process is required.

## 12. Troubleshooting

### A file does not import

- XRD needs at least two numeric columns and distinct nonnegative x/y indices.
- MPMS needs `[Data]`, temperature, field, moment, and required weight metadata.
- Heat Capacity needs Field, Sample Temp, and Samp HC.
- Resistivity needs a Bridge resistance or resistivity column.
- Try an untouched copy of the instrument output if a spreadsheet changed its
  delimiter, column names, or numeric notation.

### A plot is empty or a curve disappears

1. Check dataset visibility.
2. Right-click and select `View All`.
3. Check Scale, Offset, and fixed axis ranges.
4. On Log Y, verify that displayed values are positive.
5. Temporarily remove normalization/background processing.
6. Verify the selected MPMS/PPMS segment and plot tab.

### CIF simulation or peak fitting cannot start

- Verify a valid CIF simulation and an angle-dispersive 2θ measurement. TOF is
  not currently supported by CIF-constrained fitting.
- Check positive finite wavelength, range, lattice, and FWHM.
- Include enough measured points and visible reflections.
- Wait for a requested Stop Fit to complete before rerunning.

### A fit is unstable

- Use physically plausible initial values and bounds.
- Refine fewer correlated parameters at once.
- Inspect background, edges, foreign peaks, and outliers.
- Compare fit ranges, standard errors, and systematic residuals.
- Do not select a model solely by R² or Rwp.

### Igor does not start

- Check that Preferences points to the current `Igor64.exe`.
- With an empty path, check the Windows `.h5xp` association.
- Open the retained temporary file manually from Igor to isolate launch issues.
- Ensure at least one curve is visible.

### Open Session reports an error

- Use `.mdss` or legacy `.mdsession` without manual unzip/repack/renaming.
- A session from a newer version may not open in an older version.
- Copy the session to a local writable folder and retry.
- Reimport original DAT/CIF files if corruption is suspected.

### Recovering after an abnormal exit

Choose `Yes` in `Recover Session`, verify data and settings, then use
`Save Session As`. No prompt can mean the workspace was clean, contained no
data, ended before the 60-second interval, or closed normally. For reports, use
`Help > Create Diagnostic Bundle` and inspect the ZIP for private information.

### An output file cannot be found

Check the dialog folder, name, extension, format, and overwrite prompt. Avoid
read-only locations or actively syncing folders and test a local writable work
folder.

### Some RASX files fail conversion

Review FAILED lines for missing/corrupt/encrypted `Data0/Profile0.txt`. Resolve
existing-output or duplicate-base-name conflicts before deliberately enabling
overwrite.

## 13. Input Files and Units

| Module | Main input | Required information | Main units |
|---|---|---|---|
| XRD | XY/DAT/TXT/CSV/RASX, CIF | numeric x/y, CIF structure | degree, Å, Å⁻¹, arbitrary intensity |
| MPMS | Quantum Design DC DAT | temperature, field, moment, weight | K, Oe, emu, mol |
| Heat Cap. | PPMS DAT | Field, Sample Temp, Samp HC | Oe, K, µJ K⁻¹, J mol⁻¹ K⁻¹ |
| Resistivity | PPMS DAT | temperature/field, Bridge columns | K, Oe, Ω, Ω cm |
| Custom Plot | PPMS-style DAT | `[Data]` and column names | inherited from source columns |
| Tools / RASX Converter | RASX | `Data0/Profile0.txt` | degree, arbitrary intensity |

Names alone cannot guarantee units. Compare the instrument export settings and
header. Users are responsible for units of calculated columns and custom fits.

## 14. Reproducibility Checklist

Retain together:

1. Unmodified instrument DAT/XY files and every CIF used.
2. The `.mdss` session.
3. Numeric Export Data output and exported figures.
4. XRD peak-fit results and analysis logs.
5. Formula, sample mass, dimensions, units, ranges, and fixed parameters.
6. The Materials Data Studio version.

## 15. Shared Analysis Workflows

### 15.1 Results, recipes and sample information

Open `File > Analysis Workbench` (Ctrl+Shift+A). Check the datasets to include.
`Results & comparison` displays values, standard errors, units, point counts,
conditions and clearly marked superseded results. Enable **Show source checksum** to see source hashes in the table. Copy the table
or export CSV. Select a parameter and scalar measurement condition to create an
independent comparison graph. Conditions can be entered in Sample Registry.

![Common results and uncertainties for synthetic measurements](screenshots/63_workbench_results.png)

`Recipes & batch` captures processing settings and recorded analysis operations.
Use **Recipe steps** to add an operation, edit parameters, duplicate, remove or reorder a step. Use **Recipe JSON** to inspect or edit the same recipe. No Python or Igor source is executed by recipes. Save as `.mdsr`,
load it later, check the batch preview, then use `Preview result (no changes)`.
The preview uses a detached dataset: it does not modify the session. Run the
checked datasets only after verifying columns, physical units, fit ranges and
source-specific manual boundaries. Each dataset commits after its complete
recipe succeeds; Stop does not roll back datasets already completed. Undo is
available in the main window. Queued/running jobs are invalidated by New/Open/Undo.

Supported recipe operations include settings, arPLS, background removal, derived
columns, dependent-column refresh and the existing Curie-Weiss, low-temperature,
Debye-Einstein, Arrhenius, Mott-VRH and expression fitting functions. Typed
MPMS/heat-capacity/transport inputs use each target's own sample amount, geometry
and selected segment. Sample mass/composition are not copied by default.
Generic input columns bind by their names; ambiguous or missing bindings fail
without partly modifying that dataset. Frozen, manually edited calculated
columns are not silently overwritten. Whole-pattern XRD fitting retains its
dedicated configuration, reflection table and result logs.

![Ordered recipe and non-destructive preview controls](screenshots/64_workbench_recipes.png)

`Sample registry` links measurements across modules using a Sample ID. Enter
formula, mass in mg, dimensions in mm, notes and scalar Conditions JSON. Linking
alone does not change formula/mass/dimensions. Check the explicit override box
to replace those defaults in selected measurements; this invalidates fits.
Source file bytes and headers remain unchanged. Derived columns are marked
stale after their inputs change. Use `Recalculate dependent columns` in Custom
Plot; edited calculated columns become frozen snapshots rather than live formulas.

![Cross-module sample defaults and explicit overrides](screenshots/65_sample_registry.png)

### 15.2 Import, dataset organization and graphical ranges

Ordinary two-column .xy/.dat diffraction data go directly to the plot without a preview.
Text data with three or more columns provide a table preview for X/Y/sigma, delimiter, first numeric
row and units. A sigma column must be distinct, finite and positive. Radian
2theta values are converted to degrees explicitly. Save named instrument
templates; RASX retains its fixed first-two-column convention.

![Synthetic XRD import preview including a sigma column](screenshots/66_xrd_import_preview.png)

Ctrl/Shift-select dataset rows, then right-click for bulk visibility, styles,
duplication, removal and tags. Filtering also searches tags. The measurement-order
overview shows temperature/field and existing segment boundaries without deleting
raw points. Settings cards show their application scope. Search within a category;
click a card title to collapse it. TOF parameters appear when needed.

The plot context menu's `Edit fit range (drag handles)` links the displayed region
to numeric fit bounds. C/T-T-squared and linearized transport views convert
coordinates back to physical temperature. Heat-capacity exclusions can be added
from the draggable region. XRD whole-pattern fitting keeps its existing linked
fit/excluded regions and reflection-group updates.

### 15.3 Graph Editor integration

Transfer the displayed plot with **File > Send to Graph Editor** or
its toolbar icon. The independent editor also provides image ROI/profiles and
reviewed sharing copies. See **Help > Graph Editor Manual** inside that editor
for operating details and confidentiality limits.

### 15.4 Output, recovery, language and independent windows

The unified Export dialog owns figure size, DPI, transparency and named figure
templates. Last image options are retained. Templates include plot appearance;
loading one affects that export without silently changing global Preferences.
Main and Graph Editor Undo histories stay independent, count retained originals
as well as arrays and display their retained-memory estimate in the status bar.
This is not total process RAM. Large text and export operations run off the GUI
thread; non-interruptible writes do not advertise an immediate Stop.

`Help > Recovery Center` lists retained session and graph copies, timestamps,
sizes and metadata. Recovery opens unsaved working copies. Keep is the default;
deletion requires confirmation and does not delete original measurements.
Active owners are excluded where identifiable; legacy graph copies have unknown
ownership. Nothing expires merely because it is old. Diagnostic output previews
the exact captured logs and can redact local Windows paths before saving.

![Recovery Center with application-owned copies and explicit retention](screenshots/69_recovery_center.png)

Preferences provides optional Japanese UI captions; scientific symbols, model
codes, data names and numerical expressions retain their original meaning.
English remains the default. `Recent files / resume workspace` reopens saved
sessions/documents; `Context help` (Shift+F1) opens the relevant manual section.
Floating Command/Procedure windows can be moved between monitors. `Dock back`
reattaches the existing content without reusing floating screen coordinates;
the running sandbox/procedure is not replaced by this docking operation.

Graph Editor's `File > Processing history / command recipe…` shows persisted GUI
operations and successful mutating MDS commands. Copy the command recipe into
Command Window for review and explicit replay. Descriptive GUI history is not an
executable script; imported Igor history and procedures are never run automatically.

![Optional Japanese UI with unchanged scientific data](screenshots/70_japanese_ui.png)

## Analysis on the Mac development branch

- In Peak Fitting, expand **Le Bail · Phases**. Add imported CIFs or enter a phase name, space group and a b c α β γ in Å and degrees. Edit each phase and start a sequence from current or fitted parameters. This does not refine atomic coordinates or phase fractions.
- Install external engines separately. In the MDS menu, select a trusted GSAS-II Python environment or the FullProf directory containing fp2k. Connecting runs a local trial calculation. Connect in Peak Fitting before starting a sequence in the same workspace. Installation paths stay out of session files. GSAS-II Fobs² is the squared observed structure factor.
- Choose **Restore…** to revisit earlier settings. In a sequence row menu, restore a revision or use the fit as a starting point. Check whether changed settings require recalculation.
- In the CIF editor, select a visible 2θ measurement to compare. Editing a preset wavelength switches to Custom. The plot menu can fit Y to the visible X interval.
- In the Workbench, check selected datasets and preview the recipe. Read each sample’s messages before choosing a figure style and opening the result in Graph Editor. Preview leaves the samples unchanged.

When applying a recipe, choose whether to require success for every sample or apply only the successful results.

## Reuse an analysis and its figure on Mac

In Analysis Workbench → Recipe, select processing steps and a figure template. A star marks standard figures and a diamond marks saved figures or input presets. Preview, add series as needed and assign raw or processed columns. Create linked figure opens an editable graph without applying changes to the measurements.

Save the recipe before opening the figure. The .mdsr includes figure settings and bindings by selected dataset order and column key. After changing measurements, reload and preview again. Check series order and units, re-enter masses if needed and supply reference peaks as columns. Review annotations and legends before sharing.

Connect a trusted GSAS-II or FullProf installation in Peak Fitting. Use Engine settings to edit instrument parameters, broadening, background and refinement flags. The same editor is available for sequences using an external engine. Named presets are local to each engine on this Mac and exclude executable paths.
