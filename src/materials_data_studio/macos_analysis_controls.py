"""Describe the shared MPMS and PPMS analysis controls for the native Mac inspector."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, TypeGuard

from materials_data_studio.macos_analysis import CustomPlot, Heat, Magnetization, Transport
from materials_data_studio.macos_fields import Choice, Flag, Integer, Scalar, Text


@dataclass(frozen=True)
class Section:
    label: str
    fields: dict[str, str]
    buttons: tuple[tuple[str, str], ...] = ()
    results: tuple[str, ...] = ()


EXPORT = Section("Figure", {"figure_width": "Width (cm)", "figure_height": "Height (cm)",
                             "figure_dpi": "DPI", "transparent": "Transparent background"})
SAMPLE = {"formula": "Formula", "molar_mass": "Molar mass (g/mol)"}
FIT_RANGE = {"fit_min": "Minimum T (K)", "fit_max": "Maximum T (K)"}
REPORT_ERRORS = {"_calculate_mass", "_calculate_formula", "_create_column", "_recalculate_columns",
                 "_run_fit", "_run_low_fit", "_run_debye_fit", "_run_entropy"}
SECTIONS = {
    Magnetization: (
        Section("Sample", {"sample_weight": "Sample weight (mg)", **SAMPLE},
                (("_calculate_mass", "Calculate Molar Mass"), ("_apply_sample_information", "Apply Sample Information"))),
        Section("Display", {"legend_enabled": "Show Legend"}),
        Section("M–T / Curie–Weiss", {"mt_mode": "Plot Mode", "fit_branch": "Fit branch", "fit_t_min": "Minimum T (K)", "fit_t_max": "Maximum T (K)",
                                      "mu_eff": "Initial μ_eff", "chi0": "Initial χ₀", "fix_c": "Fix C", "fix_chi0": "Fix χ₀"},
                (("_run_fit", "Run Curie–Weiss Fit"), ("_clear_fit", "Clear Fit")), ("fit_result",)),
        Section("M–H", {"field_unit": "Field unit", "magnetization_unit": "Vertical unit", "center_zero": "Center field around zero"}),
        EXPORT,
    ),
    Heat: (
        Section("Sample", {"mass": "Sample mass (mg)", **SAMPLE, "atoms": "Atoms / formula unit"},
                (("_calculate_formula", "Calculate Formula Values"), ("_save_sample", "Apply Sample Information"),
                 ("_reset_header", "Reset to Header Values"))),
        Section("Plot", {"unit": "Heat-capacity unit", "log_y": "Logarithmic vertical axis", "legend": "Show Legend"}),
        Section("Low-Temperature Fit", {"low_min": "Minimum T (K)", "low_max": "Maximum T (K)",
                                        "show_low_residual": "Show low-temperature residuals",
                                        "low_weighted": "Weight by uncertainty", "fix_low_gamma": "Fix γ at zero"},
                (("_run_low_fit", "Run Low-Temperature Fit"), ("_clear_low_fit", "Clear Fit")), ("low_result",)),
        Section("Debye–Einstein Fit", {"de_min": "Minimum T (K)", "de_max": "Maximum T (K)",
                                     "excluded_ranges": "Excluded ranges", "einstein_terms": "Einstein terms",
                                     "show_de_residual": "Show Debye–Einstein residuals",
                                     "de_weighted": "Weight by uncertainty", "constrain_atoms": "Constrain total atom count",
                                     "gamma": "γ", "theta_d": "Debye temperature (K)", "weight_d": "Debye weight",
                                     "theta_e1": "First Einstein temperature (K)", "weight_e1": "First Einstein weight",
                                     "theta_e2": "Second Einstein temperature (K)", "weight_e2": "Second Einstein weight",
                                     "fix_gamma": "Fix γ at zero", "fix_theta_d": "Fix Debye temperature", "fix_weight_d": "Fix Debye weight",
                                     "fix_theta_e1": "Fix first Einstein temperature", "fix_weight_e1": "Fix first Einstein weight",
                                     "fix_theta_e2": "Fix second Einstein temperature", "fix_weight_e2": "Fix second Einstein weight"},
                (("_run_debye_fit", "Run Debye–Einstein Fit"), ("_clear_debye_fit", "Clear Fit")), ("de_result",)),
        Section("Residual Entropy", {"entropy_min": "Minimum T (K)", "entropy_max": "Maximum T (K)"},
                (("_run_entropy", "Integrate Residual Entropy"),), ("entropy_result",)),
        EXPORT,
    ),
    Transport: (
        Section("Bridge Geometry", {"bridge": "Bridge", "source": "Source column", "sample_width": "Width (cm)",
                                    "thickness": "Thickness (cm)", "length": "Contact length (cm)"},
                (("_save_bridge", "Apply Bridge Geometry"),), ("geometry_status",)),
        Section("Plot", {"vertical_unit": "Vertical unit", "display_mode": "Display Mode", "arrhenius_x": "Arrhenius x axis",
                         "field_unit": "Field unit", "log_y": "Logarithmic vertical axis", "legend": "Show Legend"}),
        Section("Transport Fit", {**FIT_RANGE, "vrh_dimension": "VRH dimensionality", "fit_weighted": "Weight by uncertainty"},
                (("_run_fit", "Run Transport Fit"), ("_reset_fit", "Clear Fit")), ("fit_result",)),
        EXPORT,
    ),
    CustomPlot: (
        Section("Sample", {"sample_weight": "Sample weight (mg)", "formula": "Formula"},
                (("_calculate_formula", "Calculate Formula Values"),), ("molar_mass_label", "moles_label")),
        Section("Plot", {"x_axis": "X Column", "y_axis": "Y Column", "log_y": "Logarithmic vertical axis", "legend": "Show Legend"}),
        Section("Calculated Columns", {"new_name": "New Column Name", "expression": "Expression"},
                (("_create_column", "Create Column"), ("_recalculate_columns", "Recalculate Columns")), ("variables_label",)),
        Section("Expression Fit", {"fit_formula": "Fit Expression", "fit_min": "Minimum X", "fit_max": "Maximum X"},
                (("_run_fit", "Run Expression Fit"), ("_clear_fit", "Clear Fit")), ("fit_result",)),
        EXPORT,
    ),
}


def sections(widget: Any) -> tuple[Section, ...]:
    groups = SECTIONS.get(type(widget), ())
    if not groups:
        return ()
    return (*groups, Section("Stacking", {"stack_mode": "Stacking", "stack_step": "Stack offset"}))


def option(widget: Any, name: str, label: str) -> dict[str, Any] | None:
    control = getattr(widget, name)
    if not control.isEnabled() or (isinstance(control, Choice) and not control.count()):
        return None
    field: dict[str, Any] = {"id": name, "label": label}
    if isinstance(control, Choice):
        field.update(index=control.currentIndex(), choices=[control.itemText(i) for i in range(control.count())])
    elif isinstance(control, Flag):
        field["enabled"] = control.isChecked()
    elif isinstance(control, Scalar):
        field.update(number=control.value(), minimum=control.minimum(), maximum=control.maximum())
    elif isinstance(control, Text):
        field["text"] = control.text()
    return field


def describe(widget: Any) -> list[dict[str, Any]]:
    has_dataset = bool(sections(widget)) and widget.dataset_list.current_dataset() is not None
    view = []
    for section in sections(widget):
        results = []
        for key in section.results:
            results.extend(getattr(getattr(widget, key), "rows", []))
        view.append({"id": section.label, "options": [field for key, label in section.fields.items()
                         if (field := option(widget, key, label)) is not None],
                     "buttons": [{"id": key, "name": label} for key, label in section.buttons if has_dataset],
                     "results": [getattr(widget, key).toPlainText() for key in section.results
                                 if getattr(widget, key).toPlainText()], "rows": results})
    dataset = widget.dataset_list.current_dataset()
    if dataset is not None and isinstance(widget, Heat):
        view[0]["results"] = [f"{label}: {dataset.metadata[key]}" for label, key in (
            ("Sample mass", "mass_source"), ("Molar mass", "molar_mass_source"), ("Atom count", "atoms_source")
        ) if dataset.metadata.get(key)]
    if dataset is not None and isinstance(widget, Transport):
        view[0]["results"].insert(0, widget.bridge.currentText())
    return view


def _is_heat_capacity_plot(widget: object) -> TypeGuard[Heat]:
    return isinstance(widget, Heat) and widget.plot_tabs.currentIndex() == 0


def heat_exclusions(widget: Any) -> tuple[tuple[float, float], ...] | None:
    if not _is_heat_capacity_plot(widget):
        return None
    try:
        return tuple((lo, hi) for lo, hi in widget._excluded() if 0 <= lo < hi <= widget.de_max.maximum())
    except ValueError:
        # Keep a malformed legacy value editable in the inspector.
        return ()


def set_option(widget: Any, name: str, value: Any) -> None:
    if not any(name in section.fields for section in sections(widget)):
        raise ValueError("This analysis setting is unavailable.")
    if name == "excluded_ranges" and isinstance(widget, Heat):
        previous = widget.excluded_ranges.text()
        try:
            widget.excluded_ranges.setText(str(value))
            if not all(0 <= lo < hi <= widget.de_max.maximum() for lo, hi in widget._excluded()):
                raise ValueError
        except ValueError as error:
            raise ValueError("Use increasing temperature intervals, e.g. 5-10, 15-20 K.") from error
        finally:
            widget.excluded_ranges.setText(previous)
    set_field(widget, name, value)
    widget.save_branch(name)


def set_field(widget: Any, name: str, value: Any) -> None:
    control = getattr(widget, name)
    if not control.isEnabled():
        raise ValueError("This analysis setting is disabled.")
    if isinstance(control, Choice) and type(value) is int and 0 <= value < control.count():
        control.setCurrentIndex(value)
    elif isinstance(control, Flag) and isinstance(value, bool):
        control.setChecked(value)
    elif (isinstance(control, Scalar) and type(value) in {float, int}
          and control.minimum() <= value <= control.maximum()):
        control.setValue(round(value) if isinstance(control, Integer) else value)
    elif isinstance(control, Text) and isinstance(value, str):
        control.setText(value)
    else:
        raise ValueError("Enter a value within the supported range.")
    widget.changed(name)


def fit_fields(widget: Any) -> tuple[str, str] | None:
    """Choose the fit controlled by the current horizontal coordinate."""
    if isinstance(widget, Magnetization) and widget.tabs.currentIndex() == 0:
        return "fit_t_min", "fit_t_max"
    if isinstance(widget, Heat):
        return ("low_min", "low_max") if widget.plot_tabs.currentIndex() else ("de_min", "de_max")
    if isinstance(widget, CustomPlot) or (isinstance(widget, Transport) and widget.plot_tabs.currentIndex() == 0):
        return "fit_min", "fit_max"
    return None


def set_fit_range(widget: Any, bounds: list[float], *, exclude: bool = False) -> None:
    import math

    fields = fit_fields(widget)
    if fields is None or len(bounds) != 2 or not all(math.isfinite(x) for x in bounds):
        raise ValueError("Choose a valid fit interval.")
    if isinstance(widget, Heat) and widget.plot_tabs.currentIndex() == 1:
        bounds = [math.sqrt(max(0, x)) for x in bounds]
    if isinstance(widget, Transport):
        mode = widget.display_mode.currentData()
        if mode in ("arrhenius", "vrh") and min(bounds) <= 0:
            raise ValueError("Select a positive interval.")
        if mode == "arrhenius":
            scale = 1000 if widget.arrhenius_x.currentData() == "thousand" else 1
            bounds = [scale / x for x in bounds]
        if mode == "vrh":
            bounds = [x ** -(int(widget.vrh_dimension.currentData()) + 1) for x in bounds]
    low, high = sorted(bounds)
    first, last = (getattr(widget, name) for name in fields)
    if (not first.minimum() <= low <= first.maximum() or not last.minimum() <= high <= last.maximum()
            or round(low, first.decimals()) >= round(high, last.decimals())):
        raise ValueError("Choose a distinct lower and upper bound within the fit limits.")
    if exclude:
        if not _is_heat_capacity_plot(widget):
            raise ValueError("Select a heat capacity interval in the Cp–T plot.")
        previous = widget.excluded_ranges.text().strip()
        value = (previous + ", " if previous else "") + f"{low:.4f}-{high:.4f}"
        set_option(widget, "excluded_ranges", value)
        return
    first.setValue(low)
    last.setValue(high)
    widget.save_branch(fields[0])
    widget.refresh_plot()


_STYLE_CHOICES = {
    "line_style": ["-", "--", ":", "-.", "none"],
    "marker": ["none", "o", "s", "^", "v", "d", "x", "+", "|", "dagger"],
}
_STYLE_LIMITS = {"line_width": (0, 20), "marker_size": (0, 50), "marker_edge_width": (.1, 10)}
_STYLE_LABELS = {
    "legend_text": "Legend text", "color": "Line color", "line_style": "Line style",
    "line_width": "Line width", "marker": "Marker", "marker_size": "Marker size",
    "marker_edge_width": "Marker edge width", "marker_edge_color": "Marker edge color",
    "marker_fill_color": "Marker fill color",
}


def style_fields(dataset) -> list[dict[str, Any]]:
    fields = []
    for name, label in _STYLE_LABELS.items():
        value = getattr(dataset.plot_style, name)
        field: dict[str, Any] = {"id": name, "label": label}
        if name in _STYLE_CHOICES:
            choices = _STYLE_CHOICES[name]
            field.update(choices=choices, index=choices.index(value) if value in choices else -1)
        elif name in _STYLE_LIMITS:
            low, high = _STYLE_LIMITS[name]
            field.update(number=value, minimum=low, maximum=high)
        else:
            field.update(text=value or "")
        fields.append(field)
    return fields


def set_style(widget, request):
    from matplotlib.colors import is_color_like, to_hex

    from materials_data_studio.plotting.styles import default_plot_style

    dataset = widget.dataset_list.current_dataset()
    if dataset is None or dataset.dataset_id != request["dataset"]:
        raise ValueError("Select a dataset first.")
    key = request["id"]
    if key == "reset":
        dataset.plot_style = default_plot_style(dataset.plot_order, dataset.display_name)
    else:
        value = request["value"]
        if key in _STYLE_CHOICES and type(value) is int and 0 <= value < len(_STYLE_CHOICES[key]):
            value = _STYLE_CHOICES[key][value]
        elif key in _STYLE_LIMITS and type(value) in (float, int):
            low, high = _STYLE_LIMITS[key]
            if not low <= value <= high:
                raise ValueError("Style value outside supported range.")
        elif key in _STYLE_LABELS and key.endswith("color") and isinstance(value, str):
            if key != "color" and value.strip().lower() in ("", "none"):
                value = None
            elif is_color_like(value) and value.lower() != "none":
                value = to_hex(value, keep_alpha=len(value) == 9)
            else:
                raise ValueError("Use a color name or #RRGGBB.")
        elif key != "legend_text" or not isinstance(value, str):
            raise ValueError("Invalid plot style.")
        if key == "color" and dataset.metadata.get("phase_annotation"):
            if dataset.plot_style.marker_fill_color == dataset.plot_style.color:
                dataset.plot_style.marker_fill_color = value
            dataset.plot_style.marker_edge_color = value
        setattr(dataset.plot_style, key, value)
    if isinstance(widget, Transport):
        bridge = dataset.metadata.get("measurement_branch", {}).get("bridge", widget.bridge.currentData())
        widget._bridge_setting(dataset, bridge)["style"] = dataset.plot_style.to_dict()
    widget.refresh_plot()
