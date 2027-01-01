# Graph Editor Manual

[English](graph_viewer_manual_en.md) | [日本語](graph_viewer_manual.md) · [Documentation / 文書一覧](index.md)

**Applies to:** v0.18.7

On Windows and Linux, click the Command Window caption or its arrow to show or hide the command area.

**Updated:** 2026-12-23

Prepare data, create graphs, analyze, finish and export: this guide follows the working process. Screenshots use synthetic demonstration data.

The wheel scrolls panels without changing dropdown or numeric values. Use clicks, typing, keyboard
arrows or field step buttons to edit values. Plot zoom gestures remain available.

Use the panel icons below **Workspace** to show or hide the left and right panes. Expand property sections with their chevrons. Color controls show their current color behind the hexadecimal code. Click the code to open the color picker.

Click a color control and choose **Standard** for a grid of presets or **Custom color** for the continuous palette, lightness, RGB/HSL values, and hexadecimal entry. Both tabs share **Opacity** and show **Current color** and **New color**. A new color starts at 100% opacity.

## Contents

- [1. Getting started and the workspace](#section-1)
- [2. Importing and organizing waves](#section-2)
- [3. Viewing and editing tables](#section-3)
- [4. Wave calculations and signal processing](#section-4)
- [5. Creating graphs, traces and axes](#section-5)
- [6. Formatting lines, markers, axes and text](#section-6)
- [7. Annotations, legends, drawing and mouse controls](#section-7)
- [8. Images, ColorScales and regions of interest](#section-8)
- [9. Distribution plots and contours](#section-9)
- [10. Fitting and hypothesis tests](#section-10)
- [11. Composing figures, insets and layouts](#section-11)
- [12. Saving, exporting, sending to Igor and sharing](#section-12)
- [13. Automation with Command and Python](#section-13)
- [14. Igor / IPF conversion and troubleshooting](#section-14)

## 1. Getting started and the workspace

Choose **Fit page** (a page inside four corners) to see the whole figure after zooming. In **Properties**, the symbol before each heading identifies the setting. Click the chevron to expand or collapse the section.

In Properties, click either the arrow or the bold heading to expand a section. With the keyboard, press Tab to reach a heading and Space to toggle it. In Quick Fit, the triangular Run control changes to a square Stop control while the calculation runs.


The figure sits on a paper inside the work surface. Use **Fit page** to fit its
display to the available area. The page zoom changes the on-screen view, while
**Geometry → Size** controls the figure dimensions.

Use the left-hand search to find waves, graphs and folders. Matches appear with
their parent folders. Clear the search to restore the previous expansion state.
Expand a graph in the Experiment tree or click an axis or trace on the paper
to inspect it. The breadcrumb at the top of **Properties** shows the current
graph and target. Sections can be folded independently. **Search current
properties…** searches that category in English or Japanese. Select a result
to expand its section and focus its input.

![Finding major tick length in Properties search](screenshots/102_graph_property_search.png)

### Opening Graph Editor and receiving plots

Open Graph Editor from Welcome, the **Workspace** button in Materials Analysis,
or a saved `.mdsg`. Closing Materials Analysis leaves Graph Editor open.

Select **Send to Graph Editor** to transfer the current plot.
If a graph document is already open, choose a new document, add a graph and waves,
append traces to a selected graph, or add waves only. Appended traces use the
destination graph's axes. Additions to an existing document can be undone in
one step. Transferred data stay available when the source session closes.


Graph Editor is an independent workspace for waves (numeric or text data), graphs and tables.
Open it from **Tools > Graph Editor / Igor Import**, or use **File > Open experiment / graph…** in the editor.
You can also drop `.pxp`, `.h5xp` or `.mdsg` files onto either window.

**Send to Graph Editor** in the main window also transfers visible XRD reflection-index
labels. Select them in **Text / Legend** to edit the text and formatting. Saving MDSG or exporting/sending
H5XP retains them as trace-attached text with font, color and rotation.

![Read-only Igor PXP Viewer with a generated image wave](screenshots/34_pxp_viewer.png)

Choose a wave, graph, table or procedure in the left tree. Its contents appear in the center.
Selecting a graph object opens **Properties** on the right. Drag pane dividers to resize the workspace.
In the upper toolbar, **Undo** and **Redo** follow **Save graph document**, and **Send to Igor Pro** follows **Fit page**.

![Graph editing Properties with generated demonstration data](screenshots/37_graph_editor.png)

Use **Axes > Ticks and Grids** to choose the thresholds and notation for exponential labels and to prescale their values. Grid lines can follow major ticks only or both major and minor ticks, with adjustable color, width and extent. In **Label Options > Labels**, **Axis Only** keeps the axis title and hides tick labels. **Off** hides both.

![Axis-only labels and the Label Options section](screenshots/98_graph_axis_label_options.png)

### Manage data folders

In **Data Folders**, right-click `root` or a folder to create a subfolder, rename or delete a folder, or set the current data folder. Move or remove a folder's waves before deleting it. Right-click a wave and choose **Wave Information** to inspect its type, dimensions, units, scaling and notes.

![Data folders in the left pane](screenshots/99_graph_data_folders.png)

The original PXP is not changed. Use **MDSG** to resume editing, **H5XP** to transfer to Igor, and **Export Figure** for a finished image.
Reopen saved work through **File > Open Graph Document (.mdsg / .h5xp)**.
The graph preview automatically fits the available canvas when opening saved work,
resizing the window or adjusting panel dividers. Fonts, markers and annotations scale
with the preview. Graph dimensions for figure export are set in Properties.
Save Session in the main window does not save an independent Graph Editor.
Undo/Redo (Ctrl+Z/Ctrl+Y) applies to this editor. `[Modified]` indicates unsaved edits.

Open **Help > Graph Editor Manual (English)** (F1), or its Japanese counterpart, for this guide.
**Help > Python / mds Help…** covers automation. Help stays open while you work.

![Graph Editor Help menu with generated data](screenshots/77_graph_help_menu.png)

Use **View**, immediately left of **Help**, for **Datasets panel**, **Settings panel**,
**Focus graph**, **Reset layout** and **Restore panels**. The previous row of display
buttons has been removed. **Focus graph** hides side columns and the Command / Procedure
docks without discarding data, history or procedure text. **Restore panels** returns
the previous dock arrangement. The **Command Window** and **Procedure Window** checkboxes
in View reopen or hide either dock. Separate-window and dock-back actions are also in
View. Dock size, position and visibility are retained when this editor closes.
Double-clicking a column divider also restores column widths.

### Software updates

On Mac, choose **Settings → General → Software Update**. Select `tanabe0719` to check for a newer official stable release or `pawawa-pururun` to choose from the fork’s available versions, including development builds. Save your documents before installing. Older versions may not open newer files.

On installed Windows copies, MDS checks for updates at startup and shows release notes when a newer version is available. Choose **Download update**, then **Restart and update**; unsaved sessions and graphs are confirmed before applying. **Later** leaves the current version running. Disable automatic checks using **Do not check for updates at startup**, and restore them through **Help → Check for updates at startup**. **Help → Check for updates…** always remains available in both the main window and Graph Editor. Downloads and installation require confirmation; startup never silently applies a downloaded package.

Versions before 0.15.0 do not have this feature: install the latest version once with Setup. Source/portable copies also use Setup. Settings, saved files and reference databases are retained; MDS does not send measurement data when checking for updates.

## 2. Importing and organizing waves

### Load text data

Use **Data > Load General Text…** (Ctrl+I), or drop a DAT/CSV/TSV/TXT/XY file.
Check the delimiter, first data row (1-based), and optional preceding header row.
Set each column to Number / Text / Skip and choose its wave name. Empty cells and nonnumeric text in Number columns become NaN. Row alignment is preserved.
Replacing an existing wave requires Overwrite and confirmation. Use Stop to cancel an import.

![Header removal and column-wise wave import](screenshots/42_graph_wave_import.png)

Quantum Design DAT files use the headers and measurements after `[Data]`.
Check alignment when Comment fields or trailing values are empty.

![Generated Quantum Design DAT import with Data-section headers and sparse columns](screenshots/60_quantum_design_import.png)

### Load or save Igor Text waves

Use **File > Load Igor Text Waves…** or drop an `.itx` file on Graph Editor. The waves appear in the
wave list. Select an imported 2D wave in **Graph > New Graph… > Image plot** to display a heatmap.
To save a wave, choose **Save Wave…** and the Igor Text Wave format. Scaling, units and dimension labels
are carried with the data when present.

### Create, edit, name and scale waves

Use **Data > Make / Duplicate / Rename / Delete** to organize waves.
Open **Edit Wave…**, or right-click a wave, to edit cells; commit with **Apply to Working Wave**.
Ctrl+C/Ctrl+V copies and pastes rectangular selections. Editing retains more precision than the displayed digits.
For 3D/4D data, choose the layer/chunk to edit.

![Full-precision working-wave table](screenshots/43_graph_wave_edit.png)

**Scaling** changes coordinate offset, interval and units; **Redimension** changes size.
Changes that would break X/Y/error-wave lengths are rejected. Review dependent graphs before deleting a wave.
Removing a trace alone leaves its wave intact.

**SetDimLabel…** edits dimension/position labels; **Note…** replaces or appends a note.
Label index -1 names the whole dimension; an empty label clears it.
Renaming/moving a Data Folder or moving a wave updates graph and table references.

## 3. Viewing and editing tables

Choose a table under Tables. **Table > New Table…** selects waves; drag to order columns.
**Modify Columns…** changes the name and columns. Shorter columns end in blank cells.
Double-click a cell or use **Edit cells…** to edit the wave. Apply commits; Cancel discards.
Deleting a table leaves its waves intact. Wave edits also update graphs using those waves.

![Generated multi-wave table](screenshots/52_graph_table.png)

![Generated table working-wave editor](screenshots/53_graph_table_edit.png)

Use **Data > Table Format…** for digits, numeric format, width and unit headings.
Changing display digits does not round stored values. Command also offers fonts, colors, alignment and titles.
Tables can include scaled-index (`.i`) and dimension-label (`.l`) columns. These derived columns are read-only.

## 4. Wave calculations and signal processing

### Create a calculated wave

Use **Data > Calculate Wave…** for expressions such as `signal - reference`. Copy `w1`, `w2`, etc. from the list.
Check matching coordinates/units; choose point-index arithmetic or interpolation onto the first 1D wave only when appropriate.
Out-of-range interpolation produces NaN. Verify derived physical units. Input waves are retained.

![Wave calculation and copyable symbol list](screenshots/51_graph_wave_calculation.png)

### Combine, split and resample

**Data > Concatenate… / SplitWave…** selects input order, output names and label/note handling; inspect Preview result.
Default Concatenate combines equal-length 1D waves as columns of a 2D wave. Use `/NP` for flat 1D concatenation.
SplitWave separates matrix columns or other dimensions into individual waves.

**Analysis > Resample…** selects interpolation/decimation factors, dimension, filter, window and endpoint handling.
Preview the shape and command before applying. Duplicate a wave first if changing one member would break an X/Y pair.
Resample updates the selected wave and its coordinate interval.

![Resample form and shape preview for a generated wave](screenshots/82_wave_resample.png)

**Rotate** shifts values and coordinate offset. **Unwrap** removes phase jumps using a positive period.
NaN positions remain unchanged, and accumulated corrections continue across gaps.

### Statistics, smoothing, FFT and histograms

Command provides WaveStats, Smooth, FindLevel, FFT and Histogram. Use `Help commandName` for exact arguments.
`Smooth 3,signal` updates the working wave; Duplicate it first to retain the input.
FFT supports finite even-length 1D input. For Histogram, distinguish range/bin width/count and count/density/cumulative modes.
Density normalization includes finite observations outside explicit bins, so a truncated range need not integrate to one.

## 5. Creating graphs, traces and axes

### Creating figures on macOS

1. Open the gallery from **+ → Create from Template…**. Search by name or category, browse recently used templates, favorites, your figures or saved inputs, and star templates for quick access. **⌘K** also searches by figure name.
2. Drop measurement files such as RASX, XY, CSV or DAT on the sheet. Use **Data Preview** to check headers and values. Replace files as needed. Review suggested assignments and select any missing columns. Document waves are also available.
3. Set rows (one-based and inclusive, for example 1:50), units and legends. A unit override does not rescale values. In series tables drag row numbers to reorder entries. **Copy options to all series…** copies units and row ranges and numbers the legends.
4. Order stacked XRD scans from bottom to top. A blank 2θ assignment uses the first scan’s angles. Choose a CIF or peak columns for reference data. Verify the measured wavelength for CIF calculations. In XRD condition maps supply one condition per scan in order for two or more scans on a common angle grid.
5. Use **Add series** for additional bands, phonon branches, XPS components, ρ–T, Cp–T or Raman series. Check the figure with **Preview** and choose **Create Graph**.

#### Editing figures and arranging panels

- In the Graphs sidebar, right-click a graph and choose **Duplicate Graph** or **Delete Graph…**. Copies have independent formatting and share the original waves. Deleting a graph keeps its waves. Remove a graph from any layouts that use it before deleting it. Press **⌘Z** to undo.
- Use **Appearance** for individual traces, **Axes** for limits and labels, and **Fit & notes** for legends and annotations. **Finishing** groups color palettes, style kits, finishing recipes, Auto-Polish and preflight checks. **⌥⌘C / ⌥⌘V** copy and paste styles.
- Pinch or use **⌘+ / ⌘− / ⌘0** to change preview magnification. Hover to read primary coordinates on an individual graph. Drag a rectangle to change axis limits or drag a legend or annotation to reposition it. White paper, checkerboard and system backgrounds affect the preview only. **⇧⌘C** copies PDF and **⌥⇧⌘C** copies 600 dpi PNG.
- Choose **+ → Arrange panels…** to set columns, assign graphs, leave cells empty and reorder panels. Add or update an editable layout in the document, or export a lettered PDF or SVG directly. Layouts reference the original graphs. Choose whether to synchronize X and Y limits independently. In **Axes**, check the panel being edited before applying limits. Labels change only on that panel, even when limits are synchronized.

#### Curve fitting, statistics and signal processing

Choose **Analysis → Analysis and Statistics…**, select a calculation and choose **Preview Result** before applying it. Preview again after changing inputs. **⌘Z** undoes an applied calculation.

- On an individual graph, choose a trace and fit model. Set the fitted interval and output curve range separately. Optional masks include finite nonzero entries. Use Y uncertainties as weights if available. Preview automatic estimates and residuals, then choose **Use as initial values** to adjust or hold coefficients. Residual waves retain every included point even when the preview samples them.
- For t-tests, ANOVA, correlation tests, interpolation, FFT and similar operations, choose input waves in the indicated order and specify a new output name. Smoothing changes the selected working wave in place. Review applied statistics and signal commands in **Graph Commands** (**⇧⌘K**).

#### Reuse input settings

Open a standard template or a saved figure and choose **Save Inputs…** before creating the graph. Enter a name to find it under **Figure Templates** or with ⌘K. Replace the same name to update the settings.

Add new measurement files in the same order. A unique heading in the corresponding file restores the assignment even when columns move. Document waves match by path. Choose any unmatched or ambiguous columns manually. Check units, row ranges, added series, legends, palette and normalization. The preset excludes measurements and file paths. Supply CIFs, wavelength and masses again.

**Style Kit** also preserves line patterns, marker shape, fill and outline, graph dimensions, margins and plot background. Settings absent from older kits retain their values on the target graph.

Click a table cell and Shift-click to select a range on the current page. Inspect column statistics and copy TSV. **Mask** replaces selected floating-point cells in one column with NaN and supports undo. Double-click to edit a cell. For more than 64 columns use the column controls in the inspector.


### Turn your own figure into a template

On Mac, select a graph or layout and choose **Figure Templates → Save Figure as Template…**. Reopen it under **My Figures** in the gallery, then assign numeric file columns or document waves. Import matrices or text into the document first. Save an edited figure under the same name to update the template. The steps below apply to Windows and Linux.

1. Design any graph or layout in Graph Editor. Select it and choose **Graph > Save Figure as Template…**. Give it a name. You can use a design outside the built-in list.
2. Choose **Graph > Create Graph from Template…** and select the name under **My templates**. Add files or select document waves. Assign each shared wave once, even across panels. Import matrices and text into the document first.
3. Check the suggested columns, units and row ranges. Use **Save template…** to remember the assignments. **Create Graph** adds a new figure and preserves the original. To update the design, edit the figure and repeat step 1 under the same name.

The template preserves axes, traces, error-bar references, annotations, insets and panel arrangements. Measurement arrays are excluded, but wave names and annotations may contain sample identifiers. Review fixed limits and annotations for the new data. Analysis steps are not replayed. Supply new fit curves or calculated results as inputs.

### Graph style templates

1. Edit the graph size, fonts, axes, lines and markers. Choose **Graph > Graph Style Templates > Save Current Style…** and enter a name.
2. Select another graph and choose **Apply Saved Style…** from the same menu. Axes match by name and traces by order. Extra target traces retain their styles. Data, axis limits and label text stay intact. Undo reverses the application.
3. Edit the graph and save under the same name to update the template or a new name to make a copy. Use **Delete Saved Style…** to remove a template. Templates live in your local user settings.

### Standard templates

[Compare all 27 templates in the figure gallery](template_gallery/README.md)

All 27 templates are available on first launch. On Windows and Linux choose **Graph > Create Graph from Template…** and select a graph template. On Mac choose **+ → Create from Template…**. Confirm the displayed units, which are used when wave units are blank. Edit the result and save it under a new name to create a personal template.

Choose a **Color palette** for comparisons (Journal Classic, Nature Muted, CVD Safe, Monochrome + Accent or High Contrast) or ordered sweeps (Thermal or Sequential Ink). Sort the series by increasing temperature or pressure before applying a sweep palette. The same choices are available in the analysis workspace. XRD condition maps use a separate intensity scale.

Journal Classic draws single curves, bands and phonon branches in black. Comparison series start with black, deep blue and red. Observations use dark gray, models use red and XPS backgrounds use dashed gray lines. Offset Raman spectra display intensity in arbitrary units.

New Arrhenius plots use 1000/T instead of 1/T. For identical data the slope is now 1/1000 of the previous slope. Multiply the new slope by 1000 to recover the slope against 1/T. Existing saved figures are unchanged.

**Reading the figure**

- On Windows and Linux, open **Template gallery…** to search by name or select a favorite or recently used template.
- Scatter plots show unconnected points. Assign optional symmetric uncertainties using `sigma_x` for the shared X column and `sigma_y_1`, `sigma_y_2`, etc. for each Y series. Use nonnegative values in the corresponding axis units.
- XRD condition maps use outward major and minor ticks on all four sides and Viridis for nonnegative intensity. Rietveld plots show Bragg positions for each phase and a blue residual below the observed data on the same axes. The legend reports any display scaling. The stored difference remains observed minus calculated.
- Resistivity, carrier density and mobility use a logarithmic Y axis when every series is positive and the overall maximum is at least 1,000 times the minimum. You can change the scale in the axis settings.
- Comparison curves use solid lines. Faint dashed lines mark references such as zero. XY curves with more than 80 samples connect every point without markers. Scatter plots and observations overlaid on models keep their markers. The ZFC and FC legends show the field for each series only when it is constant.

★ marks suggested series at the top of each list. Check the column name and units. For inverse susceptibility, select temperature first to prioritize matches from the same sample folder or file.

| Figure | Inputs and processing |
|---|---|
| XRD parent comparison | Add reference peak positions and relative intensities or a CIF and measured wavelength (Å) to your 2θ and intensity data. |
| Inverse susceptibility, M–H | Select molar χ (`Derived_Chi_emu_mol_Oe`) from the same sample. The raw moment template calculates χ from `Raw_moment_emu`, `Raw_field_oe`, sample mass (mg) and molar mass (g/mol). Both plot 1/(χ−χ₀). Leave χ₀ blank or zero for 1/χ or previously corrected data. Supply any fit in inverse units. M–H preserves sweep order and adds an inset when at least two distinct fields lie within 10% of the maximum absolute field around zero. |
| ρ–T, Cp–T, carrier density and mobility | Supply temperature (K) and converted values. Resistivity and molar heat capacity accept a second series. |
| MR, Hall | MR uses the mean positive resistance at zero field. If no exact zero exists, it takes the closest readings within 0.5% of the peak absolute field. Hall halves the signal difference when the paired fields sum to zero within the same tolerance on each row. |
| Arrhenius, 3D Mott VRH | Supply T (K) and ρ (Ω cm) to plot ln(ρ / 1 Ω cm) against 1000/T or T⁻¹⁄⁴. |
| Bands + DOS, phonons | Supply path coordinates and energies relative to the Fermi level or frequencies. The DOS panel shares the energy axis. |
| Nyquist, Raman, XPS | Supply Re Z and original Im Z for an equal-scale Nyquist plot. Raman offsets a second series. XPS reverses binding energy and plots measured minus supplied model below. Background and component curves are optional. |
| Tauc | Supply photon energy (eV) and absorption coefficient (cm⁻¹). Choose direct (exponent 2) or indirect (exponent 1/2) according to the transition. |

### Create a graph from a template

1. Open **Graph > Create Graph from Template…** and choose the figure type. The same button is available in an empty Graph Editor.
2. Use **Add data files…** or drop CSV, TSV, TXT, DAT, XY or RASX files onto the dialog. Existing one-dimensional numeric waves in the document are already available as inputs.
3. Use the preview to confirm the column and unit for each role. Recognizable headers are suggested. Leave **Data rows** blank to use every row, or enter `1:50` for the first 50 measurement rows, excluding headings and comments.
4. Click **Create Graph** to add an editable figure and its plotting waves to the current document. Existing waves and graphs are retained. One Undo removes the entire addition. Edit, save as `.mdsg` or export as with other graphs.

**To repeat a figure**, assign the inputs and choose **Save template…**. Next time, select the name under **My templates** and add files in the same order. The dialog matches column headings or document wave paths and reuses units, row ranges, series count, custom legend labels and normalization. Assign ambiguous or missing columns manually. Qt restores masses, phase labels and wavelengths. Check these against the new sample and measurement conditions and select the CIFs again. Measurement data is excluded. Save under the same name to update a template.

Series and reference phases have no fixed count limit. Data size limits still apply.

For **XRD stacked scans**, drop multiple two-column measurements together with parent CIF files, or use **Add reference CIF…**. Check the bottom-to-top order and enter the measured wavelength for each phase.

On macOS, add multiple CIFs for stacked scans, parent comparisons or Rietveld plots. All phases share the measured wavelength. You can normalize each scan to a maximum of 100 or normalize a condition map by its global maximum.

| Template | Inputs |
|---|---|
| XY plot | X and Y columns and units, with optional Y uncertainty. |
| Line comparison, Scatter plot, Stick spectrum | A shared X column and one or more Y series with the same unit. The series count is suggested for a single table. |
| XRD stacked scans | 2θ and intensities for one or more scans. Select the 2θ column for each separate file. Set the legend labels, optional normalization and references. |
| XRD condition map | Columns for 2θ, condition and intensity, and the condition unit. Conditions use the same angle grid. |
| XRD Rietveld display | Observations, a supplied calculated profile on the same ordered 2θ grid and phase Bragg positions. The template also draws observed minus calculated. |
| MPMS ZFC / FC molar susceptibility | Temperature (K), moment (emu), field (Oe), sample mass (mg) and molar mass (g/mol). Choose separate row ranges if sweeps are in the same column. |
| PPMS Cp/T versus T² | Temperature (K), heat capacity (µJ/K), sample and molar masses. If selected, heat capacity uncertainty is converted with the same factor and shown as error bars. |

For a CIF reference, select the phase file and supply the measured wavelength in Å. Use **Load General Text…** first if a text file needs manual import settings, then select its waves in the template dialog.

### Create a graph from waves

Use **Graph > New Graph…** to choose a plot type, Y waves, X wave (or scaling), axes and name. Select several Y waves to use a common X wave.
To use different X waves for different Y waves, choose each group and click **Queue selected X/Y pairs**.
**Append Traces** uses the same procedure. In **New Graph**, select **Create a separate graph for each trace** to create separate windows.
**Append Traces / Images…** adds to the current graph. **Replace X / Y Waves…** changes data while retaining styles.
**Reorder Traces…** lists BACK at the top and FRONT at the bottom. Drag a row or select it and use the up and down arrows.

Select a graph in the tree and choose **Edit > Duplicate Graph** or press **Ctrl+D**.
The new graph keeps its traces, axes, annotations, drawings and inset graphs.
Its appearance can be edited independently. Both graphs use the same working waves,
so editing a wave updates both graphs. Undo removes the copy in one step.

Right-click a graph in the left **Graphs** list for **Duplicate Graph**, **Rename Graph…**
or **Delete Graph…**. Renaming updates inset and Layout references. Deleting asks for
confirmation and includes that graph's inset graphs. Undo/Redo also applies to these operations.

![Create a graph from waves](screenshots/44_graph_new_graph.png)

Right-click a trace for Browse, Edit, Hide, Remove, Duplicate, Replace Wave, Modify or Quick Fit.
Remove deletes only the trace. Restore hidden traces with **Show Hidden Trace** in the blank-area menu.

![Trace context menu using generated data](screenshots/40_graph_trace_menu.png)

When opening the main window's current plot in Graph Editor, all datasets marked as visible also appear as raw, processed and available derived waves in **Data** folders. The graph contains the currently plotted curves only. Extra waves can be browsed, calculated or plotted later, and are retained when saving MDSG or sending the document to Igor.

### Selecting objects and setting axes

**Properties** outlines the entire selected trace or each selected axis, tick mark and tick label, leaving the original colors visible. Double-click an axis line, tick mark or tick label to open that axis’s settings.

**Selected object** stays above the scrolling property pages. The pages group settings by task, such as axis range, ticks, labels, line/marker style, offsets and error bars.
In **Axes**, choose one axis, **Multiple Selection…**, **Select All Axes**, **Select Horizontal Axes** or **Select Vertical Axes**.
Mixed settings are shown as **Mixed values**; Apply changes only the fields you edit and is one Undo step for all selected axes.

For custom ticks, open **Axes > Auto / Man Ticks**, choose **User Ticks from Waves**, then select a numeric **Locations** wave and a text **Labels** wave with the same number of rows.
**New From Auto Ticks** creates the two waves from the first selected axis's automatic ticks and assigns them to all selected axes.
To return to ordinary ticks, choose **Auto Ticks**. Choose **Computed Manual Ticks** to set the interval and minor divisions.
Choose the axis, select **Computed Manual Ticks**, enter **Major interval** and **Minor ticks / major interval**, then press **Apply**. You can change the interval again or return to automatic ticks. Saved manual ticks remain editable when reopening a graph.
Custom tick waves are retained in MDSG files and Igor exports.


In the Command Window, use `TickWavesFromAxis` to generate tick waves and `ModifyGraph userTicks` to assign them to an axis.

In **Geometry**, choose **Points**, **Inches**, or **Centimeters** before entering plot dimensions and margins. Changing the display unit keeps the physical dimensions. Igor's `ModifyGraph width`, `height`, and `margin` commands use points.

In **Traces → Error Bars**, enable **Error bars** and use **Options…** to choose matched-length numeric waves for the positive and negative horizontal or vertical errors. Use a constant, percentage, or square-root formula as an alternative to a wave. The same dialog sets line thickness, cap size, stroke color, a solid error band, or X/Y error boxes. In the Command Window use `ErrorBars trace Y,wave=(positiveWave,negativeWave)` or `ErrorBars trace OFF`.

In **Traces → Set as f(z)**, choose the waves that control color, marker size, marker number, or histogram-bar pattern. Color and size settings accept automatic bounds or explicit z values. For commands use `ModifyGraph zColor`, `zmrkSize`, `zmrkNum` and `zpatNum`.

### Display-only trace offsets

Trace Properties provides **Offset: X**, **Offset: Y**, **X Multiplier** and **Y Multiplier**.
The displayed value is `wave value × multiplier + offset`; multiplier 0 means unchanged, as in Igor.
These settings change the graph only and leave wave values untouched.
Drag a trace while holding **Shift** for a vertical offset, or **Shift + Alt** for a horizontal offset.
One drag is one Undo operation. Offset settings are retained when saving the graph document or exporting to Igor.

### Error bars, point ranges and multiple axes

**Graph > XY Error Bars…** selects asymmetric X/Y error waves, width, caps and color.
Trace Properties also offers cap thickness and clipping. Error-wave lengths must match the trace.
**Display points first,last** selects an index range without cutting the source. Displayed-data export and Quick Fit use this range.

Trace Properties selects X and Y axes independently. A top X axis is separate from a mirrored bottom frame.
Use left/right Y axes, named free axes, enabled intervals and crossing positions.
For image/trace overlays, the image uses bottom/left while traces use their selected axes.

![Generated image with a trace on an independent top X axis](screenshots/78_graph_axis_fidelity.png)

Text X waves create category axes. **Graph > Date Axis…** displays dates/times from the 1904 epoch or elapsed time.
Labels use ISO/English formatting rather than every OS-specific format.

### Zoom and cursors

Drag a rectangle inside the plot, then right-click for Expand / Shrink and Horiz / Vert variants.
**View All** restores autoscaling. Log/reversed axes are supported; zoom is undoable.
**Graph > Cursor…** places persistent A–J cursors on trace points with position and color.

![Rectangle-selection zoom menu using generated data](screenshots/39_graph_range_menu.png)

## 6. Formatting lines, markers, axes and text

Select an object in **Properties**. Menu selections and checkboxes take effect immediately.
Typed values take effect when you press **Enter** or leave the input field. For linked settings such as a range or user tick waves,
complete both entries.

Choose **Computed Manual Ticks** to set the reference tick, increment, common power of ten,
decimal places and emphasized minor ticks. **Set to auto values** starts from the current axis range.
Use **Tick Label Tweaks** for grouping digits, zeros, exponents and units.
Set color, line width/pattern, marker shape/size, fill/outline and display mode. Choose markers and patterns from visual samples.

![Visual marker selection](screenshots/48_graph_visual_markers.png)

### Per-point colors, sizes and markers

Point-color, point-size and marker-wave fields take waves matching the trace length.
Choose bounds, reversal, log colors and ColorScale visibility. Log colors hide nonpositive values.
Direct RGB uses an N×3/4 channel wave. Use these channels with line/marker modes.

![Generated wave-driven point colors and ColorScale](screenshots/80_graph_point_colors.png)

### Axes, ticks and physical size

Axes controls range (both ends blank for auto), linear/log scale, major interval, minor count, tick direction/length/width and mirroring.
Axis lines, labels, ticks and tick labels have separate colors; a blank color inherits the default.
Tick / label lower bound and upper bound restrict ticks/labels by coordinate without changing data or axis range.

![Independent axis/tick colors and numeric display interval on generated data](screenshots/73_graph_axis_colors.png)

Edit label text, font, size, rotation and position. Type a font name or choose an installed font.
Graph defaults and individual axis/annotation fonts are separate settings.
**Geometry** changes plot width/height, aspect and margins. Specify fonts and point dimensions for reproducible figures.
Automatic font sizing/tick placement and unavailable fonts may cause appearance differences between environments.

![Generated graph with native-point labels and extended typography controls](screenshots/79_graph_extended_fidelity.png)

![Igor-style markers and label typography with generated data](screenshots/35_pxp_markers.png)

## 7. Annotations, legends, drawing and mouse controls

### Annotations and Tags

Use **Graph > Add Annotation…** or the blank-area menu and choose **TextBox**, **Legend**, **ColorScale**, or **Tag**. A Tag attaches to a trace point and can use a line or arrow. For ColorScale you choose the source image and configure its label and ticks. Double-click an annotation to edit its type and formatting.
Double-click labels to edit text; double-click a legend/textbox or choose Modify for full editing.
Text / Frame / Position / Symbols controls text, spacing, border, background, shadow, anchor, rotation and symbols.
Change commits; Cancel discards. Annotations can be duplicated.

![Text and legend annotation editor](screenshots/45_graph_annotation.png)

Igor `\s(trace)` symbols, bold/italic and superscript/subscript formatting are supported.
**Graph > Tag…** attaches text to a trace point with arrow and offset settings.
Use `\ON`, `\OP`, `\OX` and `\OY` for names, indices and coordinates. Arbitrary expressions and image Tags are unavailable.

![Synthetic offset traces, multiple annotations and arrows](screenshots/36_pxp_offsets.png)

### Draw objects

The vertical Text and Draw toolbar provides text, line/arrow, rectangle, oval/arc, polygon/freehand and Bezier tools.
Click to place text and drag to create shapes. Esc cancels. Choose a color from **Fill color** to fill a shape. The **No fill** button below the palette also works for an annotation's **Background color**.

![Text and Draw toolbar with generated text, oval and arrow](screenshots/49_graph_drawing_toolbar.png)

For polygons, click vertices and finish with a double-click, Enter or right-click.
For Bezier curves, click a node and drag to set its tangent. Double-click the final node, or press Enter, to finish.

![Nodes and tangent vectors while creating a Bezier curve](screenshots/56_graph_bezier_creation.png)

Select an existing Bezier curve to edit nodes/tangents. Alt makes a tangent independent of the opposite handle.
Pointer selects and moves objects. Selection outlines and handles are excluded from figure exports.

![Bezier node and tangent handles with synthetic data](screenshots/54_graph_bezier_handles.png)

Double-click or right-click drawings to edit coordinates/styles. Use Cut / Copy / Clear / Duplicate or **Edit > Paste Drawing**.

In Pointer mode, select a shape and drag any of its four corner handles to resize it.
The opposite corner stays fixed. Hold **Shift** to snap the moving corner to the
10-pixel drawing grid, or **Alt** to temporarily bypass snapping. **Grid > Snap**
also enables snapping during resizing. Esc cancels the gesture and Undo restores
the previous size. Text drawings retain their font-size controls.
Layer / Arrange changes stacking; Grid controls guides/snap. Shift constrains moves horizontally/vertically; Alt temporarily bypasses snap.
Drag labels, legends, textboxes and ColorScales to move them. A completed move is one Undo step.
Reflection-index labels can also be dragged. They retain their peak attachment and store their new position relative to that peak.

![Drawing coordinates, text and style editor](screenshots/50_graph_drawing_edit.png)

## 8. Images, ColorScales and regions of interest

### Image display and colors

Choose Image plot in New Graph, or append a numeric 2D wave through Append Traces / Images.
RGB/RGBA waves are supported: uint8 channels use 0–255, other types use 0–65535.
**Graph > Image Coordinates…** selects edge waves for uneven pixels.
Edges must be strictly monotonic with one more value than the corresponding image dimension.

Images Properties sets colormap, bounds, reversal, log colors, interpolation and visibility. Log limits must be positive.
NaN pixels are normally transparent. Some Igor color tables are approximations; review important figures visually.

![Image colormap gradient samples](screenshots/55_graph_colormaps.png)

Double-click or Modify a ColorScale. Axis Labels / Frame / Position / ColorScale Main / Ticks controls position,
width/height, orientation, label, font and major/minor ticks.
Log image colors and a logarithmic ColorScale axis are separate settings. Wave-based ColorScale user ticks and a second scale axis are unavailable.

![Image ColorScale and tick editor](screenshots/47_graph_colorscale.png)

### ROI profiles and integration

**File > Image ROI / line profiles…** creates X/Y mean profiles, ROI means, sample sums or physical integrals.
Bounds use native wave coordinates independently of Swap X/Y. Physical integration requires at least 2×2 finite samples.

![Native-coordinate ROI and derived profile settings](screenshots/67_image_roi.png)

### Thresholds and masks

**Data > Rectangular ROI…** creates a mask from row/column index bounds: zero inside, one outside.
**Analysis > Image Threshold / ROI Mask…** selects the image, manual / Iterative / Otsu method, inversion, outside-ROI behavior and output.
Inspect Preview result. Default output is 0/255, with 64 for nonfinite pixels. Manual threshold equality belongs to the zero side.
Preserving original outside pixels also retains their type and NaNs.

![Generated image threshold and result preview](screenshots/83_image_threshold.png)

## 9. Distribution plots and contours

### Box Plot

Choose **Graph > New Graph… > Box plot**, then select 1D groups or a 2D wave whose columns are groups.
Trace Properties controls quartiles, whiskers, outliers, notch, raw points, mean, fences and jitter.
Statistics update when source waves change. Width and jitter placement may differ from Igor.

![Generated Box Plot and statistical Properties](screenshots/81_graph_box_plot.png)

### Violin Plot

Choose groups through **Graph > New Graph… > Violin plot**.
Set bandwidth, method, kernel, extension, density, side, outline, raw points, mean/median, jitter, colors and width.
Use consistent bandwidth/density when comparing distributions. Automatic bandwidth and screen width/jitter may differ from Igor.

![Raw groups and persistent KDE settings](screenshots/85_graph_violin.png)

### Contour

**Graph > Contour…** adds matrix contour lines or fills.
Use automatic or explicit levels. Filled contours require at least two explicit levels.
XYZ triangulation and the complete set of native contour-label/style options are unavailable.

## 10. Fitting and hypothesis tests

### Quick Fit and Curve Fitting

Choose a model in **Analysis > Quick Fit** to add a fit directly to the current graph. The trace context menu offers the same workflow.
For multiple traces, select the target. With **Fit Between Cursors / Selected Region** enabled, A and B on that trace define the inclusive fit interval.
Otherwise a selected rectangle is used, or all points if neither is available. Cursor fitting requires monotonic X.
**Weight From Error Bar Wave** uses available Y error waves as one-standard-deviation sigma; disable it when inappropriate.
Coefficients/errors appear in Command history. Curves, residuals and fit conditions are retained in the document and can be undone together.
**Add Coefficient Textbox** also adds an annotation.

For more options open **Analysis > Curve Fitting…**: choose trace, model, X limits, weights, comma-separated initial coefficients,
zero-based coefficient indexes to hold, a nonzero-inclusion mask, and whether the model curve spans the full source X range.
Blank initial coefficients request automatic guesses. Run Quick Fit, inspect coefficients/errors and the curve/residual preview,
then choose **Add Fit to Graph**. Stop interrupts the fit.
Models include line, polynomial orders 2–10, Gaussian, Lorentzian, Voigt, exponentials, sin, Hill, Sigmoid and Power.

![Curve Fitting curve, residual and coefficient preview](screenshots/46_graph_quick_fit.png)

Use **Analysis > Quick Fit > poly2D… / Gauss2D…** for a numeric image matrix. Fit a total-degree polynomial of order 1–4 or a rotated elliptical Gaussian.
The workflow creates fit, residual and coefficient waves. Display the result through New Graph > Image plot.
The complete set of Igor surface models and constraints is unavailable.

### Analysis wave processing

**Data** organizes and edits waves, **Analysis** performs calculations/signal processing, and **Statistics** provides statistical reports/tests.

- Differentiate / Integrate use wave X scaling and create a derivative or cumulative trapezoidal integral.
- Smooth offers binomial, boxcar and order-2/4 Savitzky-Golay methods with endpoint handling. It changes working waves and supports Undo.
- Convolve / Correlate select the kernel/reference first and signal second. Choose linear/acausal/circular modes, DC removal or autocorrelation as offered.
- Interpolate takes Y and optional X, producing evenly spaced linear/cubic-spline/PCHIP results. X must be strictly monotonic.
- Filter takes signal, numerator coefficients and, for IIR, denominator coefficients. Initial conditions are zero.
- Resample, Sort, Histogram, FindLevel and Compose Expression are also in Analysis. Sort reorders the optional associated wave with the key.
- Image Threshold / ROI Mask has moved to Analysis.

Check input order and use Move input up/down where needed. Preview result leaves the document unchanged; Do It applies the result.
Imported PXP files are preserved.

**Analysis > Transforms** contains FFT/Inverse FFT, Periodogram, Lomb, MultiTaper PSD, Haar DWT, Morlet CWT, Wigner-Ville and STFT.
FFT frequencies use the wave sample interval. Lomb takes Y then strictly increasing X and produces normalized power.
MultiTaper uses NW=3 and five DPSS tapers. Haar DWT requires a power-of-two length; coefficient order is final approximation followed by coarse-to-fine details.
CWT scales run from 1 to the specified maximum. STFT uses a Hann window, 50% overlap and PSD scaling.
Wigner-Ville uses the analytic signal and may contain negative values and cross terms. Display 2D results as image plots.
Normalization, methods and output layouts can differ from Igor; matching menu names do not imply numerical parity.

![Analysis and Quick Fit menu](screenshots/87_analysis_menu.png)

### Statistics and t tests

**Statistics > T-Test…** selects one-sample, independent two-sample or paired testing.
Set the null mean, two-sided/greater/less alternative, alpha and output name. Independent groups offer fractional, integer or n1+n2-2 degrees of freedom.
One-sample CI is supported. Igor-specific two-sample CI and paired CI/DF options are unavailable.
Independent groups omit nonfinite values per group; paired/correlation workflows retain only jointly finite pairs.

![T-test methods, tails, alpha and degrees of freedom](screenshots/84_t_test.png)

The Statistics menu also provides these workflows:

| Entry | Methods / input |
|---|---|
| Wave Stats | N, missing count, mean, SD, SEM, min/max, median, sum |
| F-Test / Variances Test | Variance ratio, Bartlett, Levene mean/median/10% trimmed |
| One-way ANOVA | Standard, Welch, Brown-Forsythe; Igor integer DF and fractional DF are distinguished |
| Two-way ANOVA | Complete matrix without replication or balanced 3D replicated data; no missing cells |
| Correlation Tests | Pearson, Spearman, Kendall with equal-length pairs |
| Multi-Comparison Tests | Tukey HSD on independent groups |
| Normality Tests | Jarque-Bera and Shapiro-Wilk; observe small-sample limitations |
| Circular Statistics Tests | Rayleigh uniformity in radians; approximate P |
| Chi Squared / Contingency | Observed/expected counts; integer matrix chi-square, Yates or 2x2 Fisher |
| Resampling Statistics | Bootstrap percentile CI for the mean, with resample count and seed |
| Kolmogorov-Smirnov / Two Sample Tests | Two-sample KS, one-sample KS against standard normal, Mann-Whitney, Wilcoxon, Kruskal-Wallis |
| Waves Average | Pointwise mean, SD and SEM of equally shaped/scaled waves |
| ANOVA Power | Power from degrees of freedom, noncentrality and alpha |

Results are labelled waves/tables. P is not the probability that the null hypothesis is true.
Choose assumptions and tails for the scientific question; account for multiplicity when running multiple tests.
MDS reports do not use Igor's exact result-wave layout. Unavailable methods/options are not silently substituted.

![Statistics menu](screenshots/88_statistics_menu.png)

![Statistical inputs, methods and preview](screenshots/89_statistics_form.png)

## 11. Composing figures, insets and layouts

**Graph > Subwindow…** creates one level of graph insets.
Adjust each graph's data, axes and text separately. Nested insets, panels and guides are unavailable.

**Graph > Layout…** composes up to 32 graphs on one 612×792 pt page.
Specify each graph's rectangle in points. Editing a source graph updates the layout.
Align widths, fonts and label margins, then check the finished figure through Export Figure.

![Graphs positioned in point coordinates on a Layout](screenshots/86_graph_layout.png)

## 12. Saving, exporting, sending to Igor and sharing

### Save editable work

Use **File > Save Graph Document / Save Graph Document As…** for MDSG.
It retains waves, graphs, tables and edits, and opens without the original PXP or Igor.
Existing MDSG files can be replaced. After an abnormal exit, use **Recover Graph Document…** and save the recovered work.

### H5XP and Send to Igor Pro

Save As offers **Igor HDF5 Experiment (*.h5xp)** for working waves, graphs, annotations, drawings and tables.
The entire document is included, not just the selected graph. Choose a new filename each time.
H5XP export does not change your MDSG save target or unsaved state.
Original user procedures, notebooks and unsupported objects are excluded. Save an MDSG editable master too.

The editor's **Send to Igor Pro** button or File menu creates a temporary H5XP and opens it in Igor.
It uses the Igor executable setting shared with the main window. If launch fails, open the retained H5XP at the reported path.
Review lines, text, axes, colors and unsupported settings in Igor. Use Export Figure to transfer the rendered appearance.

### Export figures and numeric data

**File > Export Figure…** opens Save Graphics File.
Same retains original dimensions; Custom sets cm/mm/in/pt dimensions. Choose SVG/PDF/EPS or PNG/JPEG/TIFF/Bitmap,
DPI, transparency, color/monochrome and destination, then Do It.
JPEG/Bitmap/EPS cannot retain transparency. EMF and To Cmd Line are unavailable.

![Igor-style Save Graphics File using generated data](screenshots/38_graph_save_graphics.png)

**File > Export Data…** (Ctrl+E) saves CSV/TSV. Select traces/images and displayed or raw values.
Displayed values include offsets, multipliers, Swap X/Y and trace point ranges. Axis range alone does not truncate exported values.
Each trace has X/Y/error columns; images use X/Y/value columns (separate components for RGB).

![Viewer-local CSV/TSV data export](screenshots/41_graph_export_data.png)

### Main-window transfer and reviewed sharing

**File > Send to Graph Editor**, or the graph-and-pencil button, transfers the displayed plot to an independent editor.
Igor is not required. Subsequent edits do not change the main analysis workspace.

Ordinary MDSG may contain original experiments, notes and source text.
Use **Create reviewed sharing copy…** to select required graphs and waves.
The copy excludes original PXP bytes, unused waves, wave notes, procedures, history and source paths.
Graph text and wave names remain: review them for sample identifiers before saving.

![Review exactly which graph data and text a sharing copy contains](screenshots/68_sharing_copy.png)

## 13. Automation with Command and Python

### Command Window

Open **View > Command Window / Procedure Window**. The Command Window starts collapsed on a fresh setup. Use the arrow beside its title to reveal inputs and output. The arrow keeps the current input and history when collapsed. Drag the divider to change the expanded height. Separate window floats a dock; Dock back returns it.
Reopen hidden docks through View.

![Separate Command and Procedure windows with explicit Dock back controls](screenshots/59_command_procedure_separate.png)

Enter a command and press Enter. Select completion suggestions with arrows and Enter; consult the syntax hint.
Up/Down recalls earlier input. Right-click the output to copy or clear it. Drag the divider above the Command Window to resize it. Enter `Help` or `Help ModifyGraph` for supported commands and settings.

![Command Window with completion and syntax help using generated data](screenshots/57_command_window.png)

```igorpro
Make/D/N=201 time,signal
SetScale/P x,0,0.05,"s",time
time=x
signal=sin(2*pi*time/3)
Display/N=Signal signal vs time
Label bottom "Time (s)"
Label left "Signal (a.u.)"
```

Semicolon-separated commands form one Undo step; a failed input is not applied.
GUI edits also display corresponding operations. The log never runs automatically.
In **Processing history / command recipe…**, copy a script marked replayable, review it, then run it explicitly.

![GUI line creation and matching drawing commands, using synthetic data](screenshots/62_gui_command_recording.png)

### Python Procedure

The editable Procedure tab uses Python. Use **Open .py / Save .py / Run All / Run Selection / Stop**.
Imported Igor source appears on read-only tabs and never runs merely by opening it.
Successful results apply together; Stop, exceptions or conflicting edits during a run discard its results.

![Python Procedure Window with read-only imported Igor source tab](screenshots/58_procedure_window.png)

```python
import numpy as np
from mds import wave, graph, transaction

with transaction("Derivative"):
    t = wave("time")
    y = wave("signal")
    d = wave.create("derivative", np.gradient(y.values, t.values))
    g = graph.new("Derivative")
    g.append(d, t)
```

Python uses the offered scientific modules and mds API in a restricted environment. Network and arbitrary file operations are unavailable.
Use working waves/explicit inputs and the editor's Export actions. The first run may take longer to prepare.
See **Help > Python / mds Help…** for available functions and examples.

![Dedicated searchable Python and mds API help](screenshots/61_procedure_help.png)

## 14. Igor / IPF conversion and troubleshooting

### Convert a reviewed copy

1. Use **Convert Igor / IPF…** and choose imported source, pasted text or Open .ipf.
2. Press **Analyze / Convert**; select an Entry routine and arguments (a JSON list).
3. Review Diagnostics / limits and Python preview. Unsupported operations show original source-line numbers.
4. Choose **Insert into Python (not run)** for a working copy.
5. Review code, wave names and units, then explicitly choose **Run All** if required.

![Explicit conversion of a synthetic Igor function with unexecuted Python preview](screenshots/71_igor_conversion.png)

Conversion does not provide full Igor execution. Unsupported operations cannot be run.
Numeric text import through `LoadWave/G` treats empty fields differently from GUI Load General Text.
Use the GUI preview for CSV files with missing columns, and verify shapes, column order, values and units after conversion.

### Input files, dialogs and parameters

During execution, Open/D opens a file chooser; NewPath asks for a folder and confirmation of text inputs.
Original inputs are not changed. Cancel or Stop aborts the operation. Input files… can prepare inputs in advance.

![Runtime file chooser opened by a synthetic macro](screenshots/74_igor_runtime_file.png)

Prompt / DoPrompt offers numeric, text and popup inputs; DoAlert displays messages and response buttons.
Parameter panels appear after initialization. Apply updates values; each named button explicitly runs its associated action.
Reopen a closed panel with Macro parameters….

![Numeric, text and popup input from a synthetic macro](screenshots/75_igor_runtime_prompt.png)

![Synthetic macro message and response buttons](screenshots/76_igor_runtime_message.png)

![Synthetic macro parameter form and explicit callback](screenshots/72_igor_parameters.png)

When opening a main-window plot, original data and plotted curves remain available even when sample dimensions are incomplete. Set sample information before transferring derived columns that require those dimensions.

### If import or appearance differs

- Check graph status and **Compatibility report…** for unsupported settings and approximations.
- Keep the original PXP and save an MDSG copy before editing. Check fonts, ranges, scaling and units.
- Export a new H5XP with the current MDS version and inspect any error line reported by Igor.
- Use PDF/SVG/PNG for rendered appearance, and MDSG for continued editing.
- Check missing values, selected ranges, interpolation, weights and test conditions when numeric results differ.

## Reusing figures and sharing on the Mac development branch

When restoring input settings, check headings, file and legend pairs, and unit conversions. For example, 250 mV converts to 0.250 V. Keep the input unit when conversion is unavailable.

In Graph Analysis, review the X wave before differentiating, integrating or computing an FFT. Resample irregular data before an FFT. For an image region, enter X min, X max, Y min and Y max to extract a profile or integral. Review a processing step and its target before running it.

Choose **Review Sharing Copy…** to inspect graphs and waves and save under a different name. Labels and annotations remain. Igor Text (.itx) exports selected numeric columns. For a panel PDF, choose the number of rows per page or leave it at zero for one page.

For X coordinates, use the plotted series, native wave scaling or an explicit numeric wave.

## Replace input files on Mac

Input presets use a hash of the file name and a column heading to match reordered files. A renamed file falls back to position and heading. Matching does not verify file contents. Review the first rows and legends when replacing files.

When using saved input settings, values are converted for supported unit pairs such as °C and K, kbar and MPa, or µΩ cm and Ω m. The Oe to T convention represents μ₀H in vacuum. Do not use it for magnetic flux density inside a sample.

On Mac, choose Peak columns in a Rietveld template and use Add Phase to assign a separate Bragg position column to each phase. Analysis Workbench also supports adding phases and saving each assignment in a recipe. For scatter plots, assign a shared X uncertainty and a separate Y uncertainty for each series.
